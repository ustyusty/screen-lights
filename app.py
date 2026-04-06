import cv2
import numpy as np
import mss
import time
import serial
ser = serial.Serial('COM3', 115200, timeout=0.1) 
time.sleep(2)

def send_to_arduino(led_colors):
    # Добавляем префикс 'ADA' перед массивом байтов
    prefix = b'ADA'
    # led_colors должен быть одномерным массивом numpy типа uint8
    data = prefix + led_colors.tobytes()
    ser.write(data)

WIN_NAME = "Ambilight_Preview"
cv2.namedWindow(WIN_NAME, cv2.WINDOW_NORMAL)

def getscreen(frame):
    small = cv2.resize(frame, (72, 24), interpolation=cv2.INTER_AREA)
    
    glow = cv2.GaussianBlur(small, (0, 0), sigmaX=21, sigmaY=9)
    
    # 3. Усиление яркости (Гамма-коррекция)
    # Чтобы слабый свет из центра был заметен на краях, возводим в степень < 1
    # Это вытянет детали из теней
    glow = np.power(glow / 255.0, 0.8) 
    
    return glow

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
        
        while True:
            # Захват экрана
            screenshot = sct.grab(monitor)
            
            # Конвертируем в numpy array (BGR для OpenCV)
            frame = np.array(screenshot)
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
            
            # Обработка
            # В основном цикле:
            glow = getscreen(frame)
            led_colors = get_led_strip_data(glow)
            send_to_arduino(led_colors)

            # Для отладки: увеличим карту glow обратно, чтобы рассмотреть "туман"
            debug_view = cv2.resize(glow, (640, 360), interpolation=cv2.INTER_NEAREST)
            cv2.imshow(WIN_NAME, debug_view)
            
            
            # Выход по 'q'
            if cv2.waitKey(1) & 0xFF in [ord('q'), ord('й')]:
                break

except KeyboardInterrupt:
    pass
finally:
    cv2.destroyAllWindows()
    print("Программа завершена.")