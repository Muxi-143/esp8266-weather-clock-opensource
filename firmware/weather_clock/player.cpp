// LAN display stream. Only the latest image is useful. One datagram per image.
#include "globals.h"

static WiFiUDP frames;
static IPAddress owner;
static uint32_t session, lastSeq, lastSeen;
static bool playing, camera;

// D5 changes the panel oscillator, independently of the network frame rate.
// Return to the Adafruit SSD1306 startup value at the end of each session.
static void setCamera(bool enabled) {
  if (enabled == camera) return;
  display.ssd1306_command(SSD1306_SETDISPLAYCLOCKDIV);
  display.ssd1306_command(enabled ? 0xF0 : 0x80);
  camera = enabled;
}
static uint8_t pixels[1024];

static void releaseScreen() {
  setCamera(false);
  session = 0;
  if (!playing) return;
  playing = false;
  lastModeSwitch = millis();
  invalidateDisplay();
}

void setupPlayer() {
  frames.begin(56464);
  server.on("/api/player", HTTP_POST, []() {
    if (server.arg("mode") != "mono1" || maintenanceCodeVisible()) {
      server.send(409, "text/plain", "busy"); return;
    }
    if (session && uint32_t(millis() - lastSeen) < 2800 && server.client().remoteIP() != owner) {
      server.send(409, "text/plain", "busy"); return;
    }
    releaseScreen();
    owner = server.client().remoteIP();
    session = ESP.random() | 1U;
    lastSeq = 0;
    lastSeen = millis();
    server.send(200, "text/plain", String(session));
  });
}

// Little endian session + ascending sequence + optional 128x64 MSB-first bitmap.
// A header alone releases the display. An echoed header acknowledges rendering.
bool pollPlayer() {
  if (session && uint32_t(millis() - lastSeen) > 2800) releaseScreen();
  int n = frames.parsePacket();
  if (n <= 0) return playing;
  uint32_t h[2];
  if (!session || (n != 1032 && n != 8) || frames.remoteIP() != owner ||
      frames.read((uint8_t*)h, 8) != 8 || h[0] != session || (h[1] & 0x7FFFFFFFU) <= lastSeq) {
    // parsePacket discards unread bytes on the next poll.
    return playing;
  }
  uint16_t port = frames.remotePort();
  if (n == 8) {
    releaseScreen();
  } else {
    if (frames.read(pixels, sizeof(pixels)) != sizeof(pixels)) return playing;
    lastSeq = h[1] & 0x7FFFFFFFU;
    setCamera((h[1] >> 31) != 0);
    playing = true;
    lastSeen = millis();
    inTransition = false;
    display.clearDisplay();
    display.setRotation(config.display_orientation & 2);
    display.drawBitmap(0, 0, pixels, 128, 64, SSD1306_WHITE);
    display.setRotation(config.display_orientation);
    display.display();
  }
  frames.beginPacket(owner, port);
  frames.write((uint8_t*)h, 8);
  frames.endPacket();
  return playing;
}

bool playerActive() { return playing; }
