from gpio import *
from time import *
try:
    from udp import *
except:
    pass

# =====================================================================
# SmartGas Detector UAS - BOARD LAB
# =====================================================================
PIN_AMONIA = A0
PIN_METANA = A1
PIN_API    = A2

PIN_LED          = 0
PIN_ALARM        = 1
PIN_FAN          = 2
PIN_SERVO_PINTU  = 3
PIN_SERVO_TANGGA = 4
PIN_SERVO_KATUP  = 5
PIN_SPRINKLER    = A3

IP_LAB, IP_CONTROL = "192.168.1.10", "192.168.1.20"
PORT_LAB, PORT_CONTROL = 5001, 5002

DEBUG = True

STATE = {"tick": 0, "kunci": None, "udp": None, "err_kirim": False, "err_terima": False, "kirim_pertama": False, "rx": False,
         "cmd": {"macet": 0, "pintu": 0, "alarm": 0, "spr": 0, "kipas": 0}}

def net_terima(*args):
    try:
        bagian = str(args[len(args) - 1]).split("|")
        if bagian[0] == "C" and len(bagian) >= 6:
            c = STATE["cmd"]
            c["macet"] = int(bagian[1]); c["pintu"] = int(bagian[2]); c["alarm"] = int(bagian[3])
            c["spr"] = int(bagian[4]); c["kipas"] = int(bagian[5])
            if not STATE["rx"]:
                STATE["rx"] = True
                print("[NET] perintah pertama dari control room diterima")
    except Exception as e:
        if DEBUG and not STATE["err_terima"]:
            STATE["err_terima"] = True
            print("[NET] paket diterima tapi gagal dibaca: " + str(e))

def net_init():
    try:
        try:
            u = UDPSocket()
        except:
            u = UDP()
        u.onReceive(net_terima)
        hasil = u.begin(PORT_LAB)
        STATE["udp"] = u
        print("[NET] UDP aktif di port " + str(PORT_LAB) + " (begin=" + str(hasil) + ")")
    except Exception as e:
        print("[NET] UDP gagal diaktifkan (" + str(e) + ")")

def net_kirim(teks):
    if STATE["udp"] is None:
        return
    try:
        STATE["udp"].send(IP_CONTROL, PORT_CONTROL, teks)
        if DEBUG and not STATE["kirim_pertama"]:
            STATE["kirim_pertama"] = True
            print("[NET] mulai mengirim ke " + IP_CONTROL + ":" + str(PORT_CONTROL))
    except Exception as e:
        if DEBUG and not STATE["err_kirim"]:
            STATE["err_kirim"] = True
            print("[NET] gagal kirim: " + str(e))

def setup():
    pinMode(PIN_AMONIA, IN)
    pinMode(PIN_METANA, IN)
    pinMode(PIN_API, IN)

    pinMode(PIN_LED, OUT)
    pinMode(PIN_ALARM, OUT)
    pinMode(PIN_FAN, OUT)
    pinMode(PIN_SERVO_PINTU, OUT)
    pinMode(PIN_SERVO_TANGGA, OUT)
    pinMode(PIN_SERVO_KATUP, OUT)
    pinMode(PIN_SPRINKLER, OUT)
    net_init()

TITIK_SKOR_NH3 = [(0, 0), (25.5, 200), (50.5, 400), (299.5, 650), (1023, 1023)]
TITIK_SKOR_CH4 = [(0, 0), (200.5, 200), (400.5, 400), (650.5, 650), (1023, 1023)]

def interpolasi(x, titik):
    if x <= titik[0][0]:
        return float(titik[0][1])
    for i in range(1, len(titik)):
        if x <= titik[i][0]:
            x0 = titik[i - 1][0]
            y0 = titik[i - 1][1]
            x1 = titik[i][0]
            y1 = titik[i][1]
            return y0 + (y1 - y0) * (x - x0) / float(x1 - x0)
    return float(titik[len(titik) - 1][1])

def logika_proposisi(amonia, metana, api):
    p = {}
    p["P1"] = amonia >= 26 and amonia <= 50
    p["P2"] = amonia >= 51 and amonia <= 299
    p["P3"] = amonia >= 300
    p["Q1"] = metana >= 201 and metana <= 400
    p["Q2"] = metana >= 401 and metana <= 650
    p["Q3"] = metana > 650
    p["R"] = api > 300
    if p["P3"] or p["Q3"] or p["R"]:
        status = "TINGGI"
    elif p["P2"] or p["Q2"]:
        status = "SEDANG"
    elif p["P1"] or p["Q1"]:
        status = "RINGAN"
    else:
        status = "NORMAL"
    return status, p

def segitiga(x, a, b, c):
    if x <= a or x >= c:
        return 0.0
    if x <= b:
        return (x - a) / float(b - a)
    return (c - x) / float(c - b)

def hitung_fuzzy_kipas(amonia, metana, api_ada):
    x = max(interpolasi(amonia, TITIK_SKOR_NH3), interpolasi(metana, TITIK_SKOR_CH4))
    u_normal = 1.0 if x <= 100 else ((300 - x) / 200.0 if x < 300 else 0.0)
    u_ringan = segitiga(x, 100, 300, 500)
    u_sedang = segitiga(x, 300, 500, 800)
    u_tinggi = 0.0 if x <= 500 else (1.0 if x >= 800 else (x - 500) / 300.0)
    total = u_normal + u_ringan + u_sedang + u_tinggi
    pwm = int((u_normal * 128 + u_ringan * 255 + u_sedang * 512 + u_tinggi * 1023) / total + 0.5)
    if api_ada:
        pwm = 1023
    return x, pwm

def atur_led(status, p, tick):
    if status == "TINGGI":
        nyala = True
    elif status == "SEDANG":
        nyala = (tick % 2 == 0)
    elif status == "RINGAN" and p["P1"]:
        nyala = ((tick // 2) % 2 == 0)
    else:
        nyala = False
    digitalWrite(PIN_LED, HIGH if nyala else LOW)

TITIK_PPM_NH3 = [(0, 0.0), (25.5, 25.0), (50.5, 50.0), (299.5, 300.0), (1023, 1000.0)]
TITIK_PPM_CH4 = [(0, 0.0), (200.5, 1000.0), (400.5, 10000.0), (650, 25000.0), (1023, 50000.0)]

def cetak_log_terminal(status, p, amonia, metana, api, pwm_nyata, skor, nyata, katup_tutup, gangguan):
    urutan_prop = ["P1", "P2", "P3", "Q1", "Q2", "Q3", "R"]
    aktif = [k for k in urutan_prop if p.get(k)]
    teks_prop = ", ".join(aktif) if len(aktif) > 0 else "-"

    ppm_nh3 = interpolasi(amonia, TITIK_PPM_NH3)
    ppm_ch4 = int(round(interpolasi(metana, TITIK_PPM_CH4)))

    if pwm_nyata <= 0:
        ket_kipas = "MATI"
    elif pwm_nyata <= 255:
        ket_kipas = "PELAN"
    elif pwm_nyata <= 512:
        ket_kipas = "SEDANG"
    else:
        ket_kipas = "CEPAT"

    if p["R"]:
        monitor = "Bahaya Kebakaran / Api Terdeteksi | APD: Pakaian tahan panas + SCBA, gunakan APAR CO2/Powder"
        speaker = "Tingkat TINGGI, api terdeteksi di lab! Tinggalkan gedung sekarang lewat tangga darurat. Jangan gunakan lift."
    elif p["Q3"]:
        monitor = "Risiko Ledakan Metana | APD: SCBA + pakaian FR antistatis, alat tanpa percikan"
        speaker = "Tingkat TINGGI, metana di lab! Tinggalkan gedung sekarang lewat tangga darurat. Jangan gunakan lift."
    elif p["P3"]:
        monitor = "Bahaya Paparan Amonia Tinggi (IDLH) | APD: SCBA + pakaian pelindung kimia kedap gas"
        speaker = "Tingkat TINGGI, amonia berbahaya di lab! Tinggalkan gedung sekarang lewat tangga darurat. Jangan gunakan lift."
    elif p["Q2"]:
        monitor = "Akumulasi Metana Sedang | APD: Respirator + detektor gas portabel, hindari sumber percikan"
        speaker = "Tingkat SEDANG, konsentrasi metana meningkat di lab. Harap waspada dan bersiap evakuasi."
    elif p["P2"]:
        monitor = "Paparan Amonia Sedang | APD: Respirator cartridge amonia (NH3) + kacamata pelindung"
        speaker = "Tingkat SEDANG, gas amonia terdeteksi di lab. Pintu darurat dibuka, ikuti prosedur keselamatan."
    elif p["P1"] or p["Q1"]:
        monitor = "Peringatan Dini Gas Ringan | APD: Masker respirator standar + sarung tangan nitril"
        speaker = "Tingkat RINGAN, terdeteksi peningkatan gas ringan di lab. Harap periksa sumber kebocoran."
    else:
        monitor = "Kondisi Lab Aman & Normal | APD: Jas lab standar + kacamata safety"
        speaker = "Kondisi NORMAL, seluruh parameter gas dan api dalam batas aman."

    if gangguan == 1:
        monitor = monitor + " [GANGGUAN AKTUATOR AKTIF]"

    print("=" * 70)
    print("STATUS: " + status + " | proposisi aktif: " + teks_prop)
    print("ADC   : Amonia:%d | Metana:%d | Api:%d" % (amonia, metana, api))
    print("PPM   : Amonia:%.1f ppm | Metana:%d ppm" % (ppm_nh3, ppm_ch4))
    print("KIPAS : PWM %d (%s), skor fuzzy %d" % (pwm_nyata, ket_kipas, int(round(skor))))
    print("MONITOR (Decision Tree): " + monitor)
    print("SPEAKER: " + speaker)
    print("AKTUATOR: Pintu=%s | Tangga=%s | Alarm=%s | Sprinkler=%s | Katup=%s" % (
        "BUKA" if nyata["pintu"] else "TUTUP",
        "BUKA" if nyata["tangga"] else "TUTUP",
        "ON" if nyata["alarm"] else "OFF",
        "ON" if nyata["spr"] else "OFF",
        "TUTUP" if katup_tutup else "BUKA"
    ))

def loop():
    amonia = analogRead(PIN_AMONIA)
    metana = analogRead(PIN_METANA)
    api    = analogRead(PIN_API)
    cmd = STATE["cmd"]

    status, p = logika_proposisi(amonia, metana, api)
    skor, pwm_cmd = hitung_fuzzy_kipas(amonia, metana, p["R"])

    # perintah otomatis
    ot = {}
    ot["pintu"] = status == "SEDANG" or status == "TINGGI"
    ot["tangga"] = status == "TINGGI"
    ot["alarm"] = status == "TINGGI"
    ot["spr"] = p["R"]
    katup_tutup = p["Q1"] or p["Q2"] or p["Q3"] or p["R"]

    # kondisi nyata (simulasi gangguan dari control room)
    nyata = {}
    for k in ot:
        nyata[k] = ot[k]
    pwm_nyata = pwm_cmd
    if cmd["macet"] == 1:
        nyata["pintu"] = False
        nyata["tangga"] = False
        nyata["alarm"] = False
        pwm_nyata = min(pwm_cmd, 255)

    # override manual: langsung aktif begitu tombol/toggle dari Control Room bernilai 1
    if cmd["pintu"] == 1:
        nyata["pintu"] = True
        nyata["tangga"] = True
    if cmd["alarm"] == 1:
        nyata["alarm"] = True
    if cmd["spr"] == 1:
        nyata["spr"] = True
    if cmd["kipas"] == 1:
        pwm_nyata = 1023

    # tulis aktuator (kode servo asli: 180 dan 1)
    atur_led(status, p, STATE["tick"])
    digitalWrite(PIN_ALARM, HIGH if nyata["alarm"] else LOW)
    analogWrite(PIN_FAN, pwm_nyata)
    customWrite(PIN_SERVO_PINTU, 180 if nyata["pintu"] else 1)
    customWrite(PIN_SERVO_TANGGA, 180 if nyata["tangga"] else 1)
    customWrite(PIN_SERVO_KATUP, 1 if katup_tutup else 180)
    digitalWrite(PIN_SPRINKLER, HIGH if nyata["spr"] else LOW)

    # kirim data ke control room
    mask_cmd = (1 if ot["pintu"] else 0) + (2 if ot["tangga"] else 0) + (4 if ot["alarm"] else 0) + (8 if ot["spr"] else 0)
    mask_nyata = (1 if nyata["pintu"] else 0) + (2 if nyata["tangga"] else 0) + (4 if nyata["alarm"] else 0) + (8 if nyata["spr"] else 0)
    net_kirim("S|%d|%d|%d|%d|%d|%d|%d" % (amonia, metana, api, pwm_cmd, pwm_nyata, mask_cmd, mask_nyata))

    kunci = (status, amonia // 5, metana // 5, api // 25, cmd["macet"], cmd["pintu"], cmd["alarm"], cmd["spr"], cmd["kipas"])
    if kunci != STATE["kunci"]:
        STATE["kunci"] = kunci
        cetak_log_terminal(status, p, amonia, metana, api, pwm_nyata, skor, nyata, katup_tutup, cmd["macet"])

    STATE["tick"] = STATE["tick"] + 1
    delay(500)

if __name__ == "__main__":
    setup()
    while True:
        loop()
