// GRAMSURAKSHA - Arduino Uno R3 sensor node (Bluetooth HC-05).
// The Uno has no Wi-Fi and cannot call any AI API. It measures and sends one JSON line every 5 s over
// Bluetooth (and USB serial). gs_bt_bridge.py on your PC reads those lines, posts them to the GRAMSURAKSHA server,
// and the server calls the AI (Groq / Claude / OpenAI). The API key therefore never touches the Arduino.
//
// Library (Library Manager): "DHT sensor library" by Adafruit (+ "Adafruit Unified Sensor" if asked).
//
// Wiring:
//  HC-SR04  TRIG D2, ECHO D3, VCC 5V, GND GND
//  DHT11    DATA D4 (3-pin module has the pull-up built in; bare 4-pin: 10k from DATA to VCC)
//  MQ-7     AO A2, DO D5 (optional), VCC 5V (heater needs about 150 mA: use a good USB supply), GND
//  Water-level  S A0, + 5V, - GND      Soil (capacitive)  AOUT A1, VCC per module (3.3-5 V), GND
//  HC-05    TXD -> D10 (Uno RX), RXD <- D11 through divider: D11 -> 1k -> RXD, RXD -> 2k -> GND. VCC 5V, GND GND.
//  Do NOT put anything on D0/D1: they are the USB serial pins used for uploading.
//  HC-05 must be paired with the PC first (PIN 1234 or 0000) and its serial baud must be 9600 (factory default).
//
// Calibration: set DEBUG_RAW to 1, open the Serial Monitor at 9600 and read the raw values
//   REF_HEIGHT_CM : measure sensor face to empty tank bottom.
//   SOIL_DRY / SOIL_WET : raw soil value in dry air and when the probe is in water.
//   WATER_TOUCH : raw A0 value halfway between dry strip and wet strip.
// Then set DEBUG_RAW back to 0 (the PC bridge ignores non-JSON lines anyway, but the Bluetooth link is slow).
//
// Output example (missing values are null, never 0):
//   {"distance_cm":24.3,"water_level_cm":5.7,"soil_moisture_pct":41.2,"water_sensor":0,"temperature_c":29.0,"humidity_pct":64,"mq7_raw":212,"valid":true}
#include <SoftwareSerial.h>
#include <DHT.h>

#define DEBUG_RAW 0

const byte TRIG = 2, ECHO = 3, DHTPIN = 4, MQ7_DO = 5, BT_RX = 10, BT_TX = 11;
const byte WLVL = A0, SOIL = A1, MQ7_AO = A2;

const float REF_HEIGHT_CM = 30.0;           // sensor face to empty tank bottom: measure yours
const int   SOIL_DRY = 600, SOIL_WET = 300; // raw 10-bit readings in dry air and in water: CALIBRATE
const int   WATER_TOUCH = 300;              // A0 raw value above this = water touching the strip: CALIBRATE
const unsigned long PERIOD_MS = 5000;
const unsigned long MQ7_WARMUP_MS = 60000UL; // MQ-7 readings are meaningless while the heater warms up
const byte PINGS = 5;                        // median of 5 pings removes single wrong echoes

SoftwareSerial bt(BT_RX, BT_TX);
DHT dht(DHTPIN, DHT11);

// Appends  "key":value,  to buf; a missing reading becomes null, never 0.
void addNum(char* buf, size_t cap, const char* key, float v, bool ok, byte dec) {
  size_t n = strlen(buf);
  if (n >= cap) return;
  if (ok) {
    char num[14]; dtostrf(v, 1, dec, num);
    if (num[0] == '-' && v > -0.05f && v < 0.05f) strcpy(num, "0");   // never print -0.0
    snprintf(buf + n, cap - n, "\"%s\":%s,", key, num);
  } else {
    snprintf(buf + n, cap - n, "\"%s\":null,", key);
  }
}

// One ultrasonic ping -> distance in cm, or -1 on timeout.
float pingCm() {
  digitalWrite(TRIG, LOW); delayMicroseconds(2);
  digitalWrite(TRIG, HIGH); delayMicroseconds(10); digitalWrite(TRIG, LOW);
  unsigned long us = pulseIn(ECHO, HIGH, 30000UL);
  if (us == 0) return -1.0f;
  return us * 0.0343f / 2.0f;
}

// Median of PINGS valid pings; returns -1 if fewer than 3 were valid.
float medianDistanceCm() {
  float d[PINGS]; byte n = 0;
  for (byte i = 0; i < PINGS; i++) {
    float x = pingCm();
    if (x >= 2.0f && x <= 400.0f) d[n++] = x;
    delay(60);                                   // let echoes die out between pings
  }
  if (n < 3) return -1.0f;
  for (byte i = 1; i < n; i++) {                 // insertion sort
    float v = d[i]; int j = i - 1;
    while (j >= 0 && d[j] > v) { d[j + 1] = d[j]; j--; }
    d[j + 1] = v;
  }
  return d[n / 2];
}

void setup() {
  Serial.begin(9600);
  bt.begin(9600);
  pinMode(TRIG, OUTPUT); pinMode(ECHO, INPUT); pinMode(MQ7_DO, INPUT);
  digitalWrite(TRIG, LOW);
  dht.begin();
}

void loop() {
  static unsigned long last = 0;
  static bool first = true;
  if (!first && millis() - last < PERIOD_MS) return;
  first = false;
  last = millis();

  // Ultrasonic: distance to water surface, then depth = reference height - distance
  float dist = medianDistanceCm();
  bool dOk = dist > 0.0f;
  float depth = REF_HEIGHT_CM - dist;
  bool wOk = dOk && depth >= -1.0f;              // a negative depth means REF_HEIGHT_CM is wrong
  if (depth < 0.0f) depth = 0.0f;

  int soilRaw = analogRead(SOIL);
  float spct = constrain((float)(soilRaw - SOIL_DRY) / (float)(SOIL_WET - SOIL_DRY) * 100.0f, 0.0f, 100.0f);
  float t = dht.readTemperature(), h = dht.readHumidity();
  bool tOk = !isnan(t), hOk = !isnan(h);
  int wlvlRaw = analogRead(WLVL);
  int wet = wlvlRaw > WATER_TOUCH ? 1 : 0;
  int mqRaw = analogRead(MQ7_AO);
  bool mqOk = millis() > MQ7_WARMUP_MS;

  char j[220] = "{";
  addNum(j, sizeof j, "distance_cm", dist, dOk, 1);
  addNum(j, sizeof j, "water_level_cm", depth, wOk, 1);
  addNum(j, sizeof j, "soil_moisture_pct", spct, true, 1);
  addNum(j, sizeof j, "water_sensor", wet, true, 0);
  addNum(j, sizeof j, "temperature_c", t, tOk, 1);
  addNum(j, sizeof j, "humidity_pct", h, hOk, 0);
  addNum(j, sizeof j, "mq7_raw", mqRaw, mqOk, 0);
  strncat(j, (dOk && tOk && hOk) ? "\"valid\":true}" : "\"valid\":false}", sizeof j - strlen(j) - 1);

#if DEBUG_RAW
  Serial.print(F("raw soil=")); Serial.print(soilRaw);
  Serial.print(F(" waterstrip=")); Serial.print(wlvlRaw);
  Serial.print(F(" mq7=")); Serial.println(mqRaw);
#endif
  Serial.println(j);   // USB (Serial Monitor at 9600)
  bt.println(j);       // Bluetooth -> PC bridge
}
