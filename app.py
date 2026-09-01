import cv2
from fastapi.responses import StreamingResponse
import numpy as np
import mss
import time
import serial
import serial.tools.list_ports
from fastapi import FastAPI, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from enum import Enum
import uvicorn
import asyncio
from concurrent.futures import ThreadPoolExecutor

NUM_TOP = 36
NUM_BOTTOM = 36
NUM_SIDE = 12
TOTAL_LEDS = NUM_TOP + NUM_BOTTOM + (NUM_SIDE * 2)
SMALL_SCREEN = (72, 24)
COM_PORT = None
BAUDRATE = 115200
FPS_TARGET = 60

class Status(Enum):
    active = "active"
    sleep = "sleep"
    fall = "fall"

class AmbilightController:
    def __init__(self, ser: serial.Serial):
        self.prev_frame_small = None
        self.prev_leds = None
        self.serial = ser
        self.smoothed = None
        self._prev_glow_map: np.ndarray | None = None
        self._just_send: str | None = None
        self._gamma = 0.5
        self._alpha = 0.99

    def set_gamma(self, value: float):
        self._gamma = float(value)

    def set_alpha(self, value: float):
        self._alpha = float(value)

    @property
    def get_prev_glow_map(self):
        return self._prev_glow_map
    
    @property
    def just_send(self):
        return self._just_send

    @property
    def gamma(self) -> float:
        return self._gamma
    
    @property
    def alpha(self) -> float:
        return self._alpha
    
    @gamma.setter
    def gamma(self, value: float):
        self._gamma = value
    
    @alpha.setter
    def alpha(self, value: float):
        self._alpha = value

    def _autocrop_black_bars(self, frame, threshold=15):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mask = gray > threshold
        rows = np.any(mask, axis=1)
        cols = np.any(mask, axis=0)
        if not np.any(rows) or not np.any(cols): return frame 
        y_indices = np.where(rows)[0]
        x_indices = np.where(cols)[0]
        return frame[y_indices[0]:y_indices[-1]+1, x_indices[0]:x_indices[-1]+1]
    
    def _update(self, new_frame: np.ndarray) -> np.ndarray:
        if self.smoothed is None:
            self.smoothed = new_frame.copy()
        else:
            self.smoothed = cv2.addWeighted(new_frame, self._alpha, self.smoothed, 1 - self._alpha, 0, self.smoothed)
        return self.smoothed

    def process_frame(self, frame: np.ndarray) -> np.ndarray:
        # frame = self._autocrop_black_bars(frame)
        small = cv2.resize(frame, SMALL_SCREEN, interpolation=cv2.INTER_LINEAR)
        glow = cv2.GaussianBlur(small, (21, 7), 0) 
        self.prev_frame_small = small.copy()
        lookUpTable = np.empty((1, 256), np.uint8)
        for i in range(256):
            lookUpTable[0, i] = np.clip(pow(i / 255.0, self._gamma) * 255.0, 0, 255)
        
        boosted = cv2.LUT(small, lookUpTable)
        
        return self._update(boosted/255.0) 

    def get_led_strip_data(self, glow_map: np.ndarray, num_top=36, num_bottom=36, num_side=12):
        h, w = glow_map.shape[:2]

        top_side = glow_map[0, np.linspace(0, w-1, num_top, dtype=int)]
        right_side = glow_map[np.linspace(0, h-1, num_side, dtype=int), -1]
        bottom_side = glow_map[-1, np.linspace(w-1, 0, num_bottom, dtype=int)]
        left_side = glow_map[np.linspace(h-1, 0, num_side, dtype=int), 0]
        full_strip = np.concatenate([top_side, right_side, bottom_side, left_side])

        return (full_strip * 255).astype(np.uint8)
    
    def write_to_serial(self, led_data: np.ndarray):
        try:
            self.serial.write(b'ADA' + b'\x00\x00' + led_data.tobytes())
            return self.serial.readline().decode().strip()
        except Exception as e:
            print(f"Fail write port: {e}")
            self.serial.close()
            exit()

    def run(self):
        try:
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                FRAME_TIME = 1.0 / FPS_TARGET

                while True:
                    start_time = time.perf_counter()
                    img = np.array(sct.grab(monitor))
                    frame = img[:, :, :3]

                    glow_map = self.process_frame(frame)
                    led_bytes = self.get_led_strip_data(glow_map)

                    self._prev_glow_map = glow_map.copy()
                    self._just_send = self.write_to_serial(led_bytes)

                    elapsed = time.perf_counter() - start_time
                    sleep_time = FRAME_TIME - elapsed
                    if sleep_time > 0.002:
                        time.sleep(sleep_time - 0.002)
                    while (time.perf_counter() - start_time) < FRAME_TIME:
                        pass

        except KeyboardInterrupt:
            pass
        finally:
            try:
                self.write_to_serial(np.zeros((TOTAL_LEDS * 3,), dtype=np.uint8))
                self.serial.close()
            except Exception:
                pass
    
    async def stop(self):
        self.write_to_serial(np.zeros((TOTAL_LEDS * 3,), dtype=np.uint8))
        self.serial.close()

class AmbilightManager:
    def __init__(self):
        self.controller: AmbilightController | None = None
        self.port = self._find_arduino()
        self.status: Status | None = None
        self._task: asyncio.Task | None = None
        self._executor = ThreadPoolExecutor(max_workers=1)

    async def start(self):
        try:
            if self.port is None:
                raise RuntimeError("Arduino not found. Connect the board and try again.")

            ser = serial.Serial(self.port, BAUDRATE, timeout=1, write_timeout=0)
            await asyncio.sleep(2)
            self.controller = AmbilightController(ser)
            loop = asyncio.get_event_loop()
            self._task = loop.run_in_executor(
                self._executor,
                self.controller.run,
            )
            self.status = Status.active
            return {"status": "Ambilight Controller started."}
        except Exception as e:
            self.status = Status.fall
            return {"error": str(e)}

    def get_status(self):
        if self.controller:
            return Status.active
        else:
            return Status.sleep
        
    def what_i_send(self):
        if self.controller:
            return self.controller.just_send
        else:
            return None

    async def stop(self):
        if self.controller:
            await self.controller.stop()
            self.controller = None
            self.status = Status.sleep
            if self._task:
                self._task.cancel()
            return {"status": "stopped"}
        return {"status": "already stopped"}

    def _find_arduino(self):
        for port in serial.tools.list_ports.comports():
            if 'Arduino' in port.description or 'CH340' in port.description:
                return port.device
        return None
    
    def get_frames(self):
        while True:
            if self.controller is None:
                return {"status": "Ambilight Controller is not running."}

            frame = self.controller.get_prev_glow_map
            if frame is None or frame.size == 0:
                frame = np.zeros((240, 720, 3), dtype=np.uint8)
            else:
                frame = np.asarray(frame)
                frame = cv2.resize(frame, (1440, 480), interpolation=cv2.INTER_LINEAR)
                if frame.dtype != np.uint8:
                    frame = np.clip(frame, 0.0, 1.0)
                    frame = (frame * 255).astype(np.uint8)

            _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            frame_bytes = buffer.tobytes()
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")

def get_manager():
    if not hasattr(app.state, "manager"):
        app.state.manager = AmbilightManager()
    return app.state.manager

@app.get("/")
async def root():
    return FileResponse("static/index.html")

@app.post("/set_alpha")
async def set_alpha(alpha: float, manager: AmbilightManager = Depends(get_manager)):
    if manager.controller:
        manager.controller.alpha = alpha
        return {"status": "Alpha set", "alpha": alpha}
    else:
        return {"status": "Ambilight Controller is not running."}
    
@app.post("/set_gamma")
async def set_gamma(gamma: float, manager: AmbilightManager = Depends(get_manager)):
    if manager.controller:
        manager.controller.gamma = gamma
        return {"status": "Gamma set", "gamma": gamma}
    else:
        return {"status": "Ambilight Controller is not running."}
    
@app.get("/get_alpha")
async def get_alpha(manager: AmbilightManager = Depends(get_manager)):
    if manager.controller:
        return {"alpha": manager.controller.alpha}
    else:
        return {"status": "Ambilight Controller is not running."}
    
@app.get("/get_gamma")
async def get_gamma(manager: AmbilightManager = Depends(get_manager)):
    if manager.controller:
        return {"gamma": manager.controller.gamma}
    else:
        return {"status": "Ambilight Controller is not running."}

@app.get("/what_i_send")
async def what_i_send(manager: AmbilightManager = Depends(get_manager)):
    return {"data": manager.what_i_send()}

@app.get("/video_feed")
async def video(manager: AmbilightManager = Depends(get_manager)):
    if manager.controller:
        return StreamingResponse(manager.get_frames(), media_type="multipart/x-mixed-replace; boundary=frame")
    else:
        return {"status": "Ambilight Controller is not running."}

@app.get("/start")
async def start(manager: AmbilightManager = Depends(get_manager)):
    await manager.start()
    return {"status": manager.get_status().value}

@app.get("/stop")
async def stop(manager: AmbilightManager = Depends(get_manager)):
    if manager.controller:
        await manager.stop()
    return {"status": manager.get_status().value}

if __name__ == "__main__":
    uvicorn.run("app:app", host="localhost", port=8080, reload=True)