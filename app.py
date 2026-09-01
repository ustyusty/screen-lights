import cv2
import numpy as np
import mss
from enum import Enum
# import time
# import serial
# ser = serial.Serial('COM3', 115200, timeout=0.1) 
# time.sleep(2)

# def send_to_arduino(led_colors):
#     # Добавляем префикс 'ADA' перед массивом байтов
#     prefix = b'ADA'
#     # led_colors должен быть одномерным массивом numpy типа uint8
#     data = prefix + led_colors.tobytes()
#     ser.write(data)

WIN_NAME = "Ambilight_Preview"
cv2.namedWindow(WIN_NAME, cv2.WINDOW_NORMAL)
class Sourse(Enum):
    monitor = 'monitor'
    image = 'image'

IMAGE_PATH = './1.jpg'

SOURCE = Sourse.image

SMALL_SCREEN = (72, 24)

class ExponentialSmoothing:
    def __init__(self, alpha, gamma):
        self._alpha = alpha
        self.smoothed = None
        self.gamma = gamma

    def _update(self, new_frame):
        if self.smoothed is None:
            self.smoothed = new_frame.copy()
        else:
            self.smoothed = cv2.addWeighted(new_frame, self.alpha, self.smoothed, 1 - self.alpha, 0, self.smoothed)
        return self.smoothed

    def getscreen(self, frame: np.ndarray):
        small = cv2.resize(frame, SMALL_SCREEN, interpolation=cv2.INTER_AREA)
        mask = np.zeros(SMALL_SCREEN)
        glow = cv2.GaussianBlur(small, (0, 0), sigmaX=21, sigmaY=9)
        
        # Переводим в HSV
        hsv = cv2.cvtColor(glow.astype(np.uint8), cv2.COLOR_BGR2HSV)
        hsv = hsv.astype(np.float32)
        
        lookUpTable = np.empty((1, 256), np.uint8)
        for i in range(256):
            lookUpTable[0, i] = np.clip(pow(i / 255.0, self.gamma) * 255.0, 0, 255)
        
        boosted = cv2.LUT(small, lookUpTable)

        
        return self._update(boosted/255.0)
    
    @property
    def alpha(self):
        return self._alpha

    @alpha.setter
    def alpha(self, new_alpha):
        self._alpha = new_alpha

def get_led_strip_data(glow_map, num_top=36, num_bottom=36, num_side=12):
    # glow_map имеет размер (24, 72) - (высота, ширина)
    h, w = glow_map.shape[:2]
    
    # Собираем верхнюю сторону (слева направо)
    top_side = glow_map[0, np.linspace(0, w-1, num_top, dtype=int)]
    
    # Собираем правую сторону (сверху вниз)
    right_side = glow_map[np.linspace(0, h-1, num_side, dtype=int), -1]
    
    # Собираем низ (справа налево - как обычно идет лента)
    bottom_side = glow_map[-1, np.linspace(w-1, 0, num_bottom, dtype=int)]
    
    # Собираем лево (снизу вверх)
    left_side = glow_map[np.linspace(h-1, 0, num_side, dtype=int), 0]
    
    # Объединяем в один массив цветов для всей ленты
    full_strip = np.concatenate([top_side, right_side, bottom_side, left_side])
    return (full_strip * 255).astype(np.uint8)

try:
    with mss.mss() as sct:
        # Выбираем монитор (1 - основной)
        monitor = sct.monitors[1]
        smoother = ExponentialSmoothing(alpha=0.4)
        if SOURCE == Sourse.image:
            try:
                image = cv2.imread(IMAGE_PATH)
            except Exception as e:
                raise e 
        while True:
            # Захват экрана
            if SOURCE == Sourse.monitor:
                screenshot = sct.grab(monitor)
            else:
                screenshot = image
            
            # Конвертируем в numpy array (BGR для OpenCV)
            frame = np.array(screenshot)
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
            
            glow = smoother.getscreen(frame)

            # led_colors = get_led_strip_data(glow)
            # send_to_arduino(led_colors)

            debug_view = cv2.resize(glow, (320, 180), interpolation=cv2.INTER_NEAREST)
            cv2.imshow(WIN_NAME, debug_view)
            
            
            # Выход по 'q'
            if cv2.waitKey(1) & 0xFF in [ord('q'), ord('й')]:
                break

except KeyboardInterrupt:
    pass
finally:
    cv2.destroyAllWindows()
    print("Программа завершена.")