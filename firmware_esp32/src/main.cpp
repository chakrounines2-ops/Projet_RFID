/*
 * ESP32 + RC522 : lit l'UID d'un tag NFC (MIFARE 13,56 MHz) et l'envoie a Flask.
 *
 * Cablage RC522 -> ESP32 (alimentation en 3,3 V UNIQUEMENT, jamais 5 V) :
 *   SDA (SS) -> GPIO 5      SCK  -> GPIO 18
 *   MOSI     -> GPIO 23     MISO -> GPIO 19
 *   RST      -> GPIO 22     3.3V -> 3V3     GND -> GND     IRQ -> (non connecte)
 *
 * Poste de stock : badge de l'employe, puis tag de la piece, puis l'ecran /poste
 * (sur le PC) demande Ajouter / Retirer et la quantite.
 *
 * Reponses du serveur (code HTTP) :
 *   200 = badge ou piece reconnu   -> 2 clignotements courts
 *   404 = tag inconnu              -> 1 clignotement long
 *   autre (403 badge requis, 500, WiFi...) -> 3 clignotements rapides
 */
#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <SPI.h>
#include <MFRC522.h>
#include "config.h"

#define SS_PIN   5
#define RST_PIN  22
#define LED_PIN  2            // LED integree de la carte

MFRC522 rfid(SS_PIN, RST_PIN);

String dernierUid = "";
unsigned long dernierScan = 0;
const unsigned long DELAI_MEME_TAG_MS = 2000;   // evite d'envoyer 10 fois le meme scan

void clignoter(int fois, int dureeMs) {
  for (int i = 0; i < fois; i++) {
    digitalWrite(LED_PIN, HIGH);
    delay(dureeMs);
    digitalWrite(LED_PIN, LOW);
    delay(dureeMs);
  }
}

void connecterWifi() {
  if (WiFi.status() == WL_CONNECTED) return;

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connexion WiFi");

  unsigned long debut = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - debut < 15000) {
    delay(500);
    Serial.print(".");
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("\nWiFi OK, IP ESP32 : ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("\nWiFi indisponible, nouvel essai plus tard.");
  }
}

String lireUid() {
  String uid = "";
  for (byte i = 0; i < rfid.uid.size; i++) {
    if (rfid.uid.uidByte[i] < 0x10) uid += "0";
    uid += String(rfid.uid.uidByte[i], HEX);
  }
  uid.toUpperCase();
  return uid;
}

int envoyerScan(const String& uid) {
  if (WiFi.status() != WL_CONNECTED) return -1;

  HTTPClient http;
  http.begin(SERVER_URL);
  http.setTimeout(5000);
  http.addHeader("Content-Type", "application/json");

  String corps = String("{\"uid\":\"") + uid + "\"}";
  int code = http.POST(corps);

  if (code > 0) {
    Serial.printf("Reponse %d : %s\n", code, http.getString().c_str());
  } else {
    Serial.printf("Erreur HTTP : %s\n", http.errorToString(code).c_str());
  }
  http.end();
  return code;
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);

  SPI.begin(18, 19, 23, SS_PIN);   // SCK, MISO, MOSI, SS
  rfid.PCD_Init();
  Serial.println("RC522 pret. Approche un tag...");

  connecterWifi();
}

void loop() {
  connecterWifi();   // se reconnecte si le WiFi a saute

  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial()) return;

  String uid = lireUid();
  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();

  if (uid == dernierUid && millis() - dernierScan < DELAI_MEME_TAG_MS) return;
  dernierUid = uid;
  dernierScan = millis();

  Serial.println("Tag detecte : " + uid);
  int code = envoyerScan(uid);

  if (code == 200)      clignoter(2, 150);
  else if (code == 404) clignoter(1, 700);
  else                  clignoter(3, 80);
}