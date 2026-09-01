#include <FastLED.h>

#define NUM_BOTTOM 36
#define NUM_SIDE   12
#define NUM_TOP    36
#define NUM_LEDS    96
#define DATA_PIN    6
#define CHIPSET     WS2813
#define COLOR_ORDER GRB
#define BAUDRATE    115200
#define SERIAL_TIMEOUT 5000

CRGB leds[NUM_LEDS];
bool firstStart = true;
long long lastDataTime = 0;

const int ANIMATION_DURATION = 2000;
unsigned long animationStartTime = 0;
int animationStep = 0;

const char magic[] = "ADA";

void SmoothlyBrightnessUp(int targetBrightness,int stepBrightness = 5, int stepDelay = 5) {
  for (int b = 0; b <= targetBrightness; b += stepBrightness) { 
    FastLED.setBrightness(b);
    FastLED.show();
    delay(stepDelay);
  }
}

void SmoothlyBrightnessDown(int startBrightness, int stepBrightness = 5, int stepDelay = 5) {
  for (int b = startBrightness; b >= 0; b -= stepBrightness) { 
    FastLED.setBrightness(b);
    FastLED.show();
    delay(stepDelay);
  }
}

void setup() {
  FastLED.addLeds<CHIPSET, DATA_PIN, COLOR_ORDER>(leds, NUM_LEDS).setCorrection(TypicalLEDStrip);
  FastLED.setBrightness(0);
  FastLED.clear();
  FastLED.show();
  runStartup();
  Serial.begin(BAUDRATE);
}

void loop() {
  // if (Serial.available() == 0) {
  //   if (millis() - lastDataTime > SERIAL_TIMEOUT) {
  //     runWaiting(); 
  //     lastDataTime = millis(); 
  //   }
  //   return; 
  // }
  unsigned long startWait = millis();

  for (int i = 0; i < 3; ) {
    if (Serial.available() > 0) {
      if (Serial.read() == magic[i]) i++;
      else i = 0;
    }
    if (millis() - startWait > 100) return; 
  }

  while (Serial.available() < 2);
    Serial.read(); Serial.read();
  int ledCount = 0;
  for (int i = 0; i < NUM_LEDS; i++) {
    while (Serial.available() < 3);
    leds[i].r = Serial.read();
    ledCount++;
    leds[i].g = Serial.read();
    ledCount++;
    leds[i].b = Serial.read();
    ledCount++;
  }
  String msg = "Data received " + String(ledCount) + " 30 led = (" + String(leds[30].r) + "," +String(leds[30].g) + "," +  String(leds[30].b) + ")";
  Serial.println(msg);

  // if (firstStart) {
  //   SmoothlyBrightnessUp(200);
  //   firstStart = false;
  // } else {
    FastLED.setBrightness(200); 
    FastLED.show();
  // }

  lastDataTime = millis();
}

void runWaiting(void) {
  for(int i = 0; i < 50; i++) {
    fadeToBlackBy(leds, NUM_LEDS, 15);
    FastLED.show();
    delay(15);
  }
  FastLED.clear();

  CRGB ambientColor = CRGB(255, 147, 41); // 2200K
  uint8_t minBright = 30; 
  uint8_t maxBright = 120;

  uint32_t waitStartTime = millis();
  
  while (Serial.available() == 0) {
    uint32_t elapsed = millis() - waitStartTime;
    uint8_t baseBrightness = 0;

    if (elapsed < 5000) baseBrightness = minBright;
    else if (elapsed < 20000) baseBrightness = map(elapsed, 5000, 20000, minBright, maxBright);
    else baseBrightness = maxBright;

    uint8_t noise = inoise8(millis() / 4); 
    
    uint8_t flicker = sqrt(baseBrightness) * noise / 50; 
    
    uint8_t finalBrightness = qsub8(baseBrightness, flicker);
    
    if (finalBrightness < 1) finalBrightness = 1; 
    fill_solid(leds, NUM_LEDS, ambientColor);
    FastLED.setBrightness(finalBrightness);
    FastLED.show();

    delay(20); 
  }

  uint8_t currentB = FastLED.getBrightness();
  SmoothlyBrightnessDown(currentB);
  
  FastLED.clear(true);
  FastLED.setBrightness(200); 
  firstStart = true;
}

void runStartup() {
  FastLED.clear();
  FastLED.setBrightness(200);

  for(int b = 100; b < 255; b += 2) {
    fill_solid(leds, NUM_LEDS, CHSV(0, 3, b));
    FastLED.show();
    delay(5);
  }
  for(int b = 255; b > 100; b -= 2) {
    fill_solid(leds, NUM_LEDS, CHSV(0, 3, b));
    FastLED.show();
    delay(10);
  }

  for(int i = 0; i < 50; i++) {
    fadeToBlackBy(leds, NUM_LEDS, 30);
    FastLED.show();
    delay(20);
  }
}