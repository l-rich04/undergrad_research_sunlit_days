/*
 * Sunlit Days - node packet test
 *
 * Builds the 11-byte v1 packet from docs/packet-format.md using made-up
 * readings, then prints it to serial as hex. No sensors, no radio yet.
 *
 * The packing below is the real thing: the same byte layout the node
 * will eventually transmit over LoRa. Only the readings are fake, and
 * only the transport is serial instead of radio.
 *
 * Works on any Arduino. Open Serial Monitor at 115200 baud.
 */

const uint8_t PACKET_VERSION = 1;
const uint8_t PACKET_BYTES   = 11;
const uint16_t SEND_INTERVAL = 2000;   // ms between packets

uint8_t  packet[PACKET_BYTES];
uint16_t counter = 0;
uint32_t lastSend = 0;

// --- fake readings, drifting slowly so the display has something to do
float tempC    = 8.4;
float humidity = 71;
float windMs   = 2.6;
uint16_t tips  = 0;
float pressHpa = 934.0;

/*
 * Write a 16-bit value into two bytes, most significant byte first.
 * This is "big-endian", and the spec says both sides must use it.
 * Get the order wrong and 24.3 decodes as 1224.7.
 *
 *   v >> 8   shifts the top 8 bits down into the low byte
 *   v & 0xFF keeps only the bottom 8 bits
 */
void putU16(uint8_t *dest, uint16_t v) {
  dest[0] = (uint8_t)(v >> 8);
  dest[1] = (uint8_t)(v & 0xFF);
}

void buildPacket() {
  // Scale and offset exactly as the spec table says, then pack.
  int16_t  tempRaw  = (int16_t)lround(tempC * 10.0);        // scale 10, signed
  uint8_t  humRaw   = (uint8_t)lround(humidity);            // scale 1
  uint16_t windRaw  = (uint16_t)lround(windMs * 10.0);      // scale 10
  uint8_t  pressRaw = (uint8_t)lround(pressHpa - 850.0);    // offset 850

  packet[0] = PACKET_VERSION;
  putU16(&packet[1], counter);
  putU16(&packet[3], (uint16_t)tempRaw);   // signed value, same two bytes
  packet[5] = humRaw;
  putU16(&packet[6], windRaw);
  putU16(&packet[8], tips);
  packet[10] = pressRaw;
}

void printPacketHex() {
  for (uint8_t i = 0; i < PACKET_BYTES; i++) {
    if (packet[i] < 0x10) Serial.print('0');   // keep two digits per byte
    Serial.print(packet[i], HEX);
  }
  Serial.println();
}

// Nudge each reading a little so the numbers move realistically.
void driftReadings() {
  tempC    += (random(-20, 21) / 100.0);
  humidity += (random(-40, 41) / 100.0);
  windMs   += (random(-30, 31) / 100.0);
  pressHpa += (random(-10, 11) / 100.0);

  if (tempC < -5)    tempC = -5;
  if (tempC > 25)    tempC = 25;
  if (humidity < 30) humidity = 30;
  if (humidity > 99) humidity = 99;
  if (windMs < 0)    windMs = 0;
  if (windMs > 14)   windMs = 14;
  if (pressHpa < 915) pressHpa = 915;
  if (pressHpa > 950) pressHpa = 950;

  if (random(0, 25) == 0) tips++;   // an occasional bucket tip
}

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) { }   // MKR boards need a moment
  randomSeed(analogRead(A0));
}

void loop() {
  if (millis() - lastSend >= SEND_INTERVAL) {
    lastSend = millis();
    driftReadings();
    buildPacket();
    printPacketHex();
    counter++;
  }
}
