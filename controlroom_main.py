from gpio import *
from time import *
try:
    from udp import *
except:
    pass

# =====================================================================
# SmartGas Detector UAS - BOARD CONTROL ROOM (Tombol Langsung Aktif)
# =====================================================================
PIN_MODE, PIN_BTN_PINTU, PIN_BTN_ALARM, PIN_BTN_SPR, PIN_BTN_KIPAS, PIN_GANGGUAN = 0, 1, 2, 3, 4, 5
PIN_LED_HIJAU, PIN_LED_ORANYE, PIN_LED_MERAH, PIN_SPEAKER = A0, A1, A2, A3

IP_LAB, IP_CONTROL = "192.168.1.10", "192.168.1.20"
PORT_LAB, PORT_CONTROL = 5001, 5002

DEBUG = True

STATE = {"tick": 0, "kunci": None, "udp": None, "err_kirim": False, "err_terima": False, "kirim_pertama": False, "lab": None, "terakhir": -99, "gagal_prev": (),
         "man": {"pintu": 0, "alarm": 0, "spr": 0, "kipas": 0}}

def net_terima(*args):
    try:
        b = str(args[len(args) - 1]).split("|")
        if b[0] == "S" and len(b) >= 8:
            if STATE["lab"] is None:
                print("[NET] data pertama dari lab diterima")
            STATE["lab"] = [int(b[1]), int(b[2]), int(b[3]), int(b[4]), int(b[5]), int(b[6]), int(b[7])]
            STATE["terakhir"] = STATE["tick"]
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
        hasil = u.begin(PORT_CONTROL)
        STATE["udp"] = u
        print("[NET] UDP aktif di port " + str(PORT_CONTROL) + " (begin=" + str(hasil) + ")")
    except Exception as e:
        print("[NET] UDP gagal diaktifkan (" + str(e) + ")")

def net_kirim(teks):
    if STATE["udp"] is None:
        return
    try:
        STATE["udp"].send(IP_LAB, PORT_LAB, teks)
        if DEBUG and not STATE["kirim_pertama"]:
            STATE["kirim_pertama"] = True
            print("[NET] mulai mengirim ke " + IP_LAB + ":" + str(PORT_LAB))
    except Exception as e:
        if DEBUG and not STATE["err_kirim"]:
            STATE["err_kirim"] = True
            print("[NET] gagal kirim: " + str(e))

def setup():
    for pin in [PIN_MODE, PIN_BTN_PINTU, PIN_BTN_ALARM, PIN_BTN_SPR, PIN_BTN_KIPAS, PIN_GANGGUAN]:
        pinMode(pin, IN)
    for pin in [PIN_LED_HIJAU, PIN_LED_ORANYE, PIN_LED_MERAH, PIN_SPEAKER]:
        pinMode(pin, OUT)
    net_init()
    print("Control room siap. Klik Toggle D1=Pintu, D2=Alarm, D3=Sprinkler, D4=Kipas (pastikan D5=0).")

TITIK_CH4 = [(0, 0), (200, 5000), (400, 10000), (650, 25000), (1023, 50000)]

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

def ppm_amonia(adc):
    return float(adc)

def ppm_metana(adc):
    return interpolasi(adc, TITIK_CH4)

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

def decision_tree(nh3_ppm, ch4_ppm, api_adc):
    if ch4_ppm <= 5111.8:
        if nh3_ppm <= 25.8:
            if api_adc <= 338.0:
                if nh3_ppm <= 22.3:
                    return "Normal"
                else:
                    if nh3_ppm <= 22.8:
                        return "Bocor Ringan Amonia"
                    else:
                        return "Normal"
            else:
                return "Kebakaran Kritis"
        else:
            if nh3_ppm <= 56.5:
                if api_adc <= 316.7:
                    return "Bocor Ringan Amonia"
                else:
                    if api_adc <= 345.8:
                        return "Bocor Ringan Amonia"
                    else:
                        return "Kebakaran Kritis"
            else:
                if api_adc <= 318.9:
                    return "Paparan Amonia Berat"
                else:
                    return "Kebakaran Kritis"
    else:
        if ch4_ppm <= 10257.0:
            if nh3_ppm <= 54.9:
                if api_adc <= 316.8:
                    return "Bocor Ringan Metana"
                else:
                    if nh3_ppm <= 50.5:
                        return "Kebakaran Kritis"
                    else:
                        return "Paparan Amonia Berat"
            else:
                if api_adc <= 303.4:
                    return "Paparan Amonia Berat"
                else:
                    return "Kebakaran Kritis"
        else:
            if api_adc <= 316.8:
                if api_adc <= 303.2:
                    return "Risiko Ledakan Metana"
                else:
                    if nh3_ppm <= 233.7:
                        return "Risiko Ledakan Metana"
                    else:
                        return "Kebakaran Kritis"
            else:
                return "Kebakaran Kritis"

APD = {
    "Normal": "-",
    "Bocor Ringan Amonia": "respirator/SCBA + sarung tangan kimia",
    "Bocor Ringan Metana": "SCBA (tabung udara) + pakaian FR antistatis",
    "Paparan Amonia Berat": "hazmat Level A + SCBA (tabung udara)",
    "Risiko Ledakan Metana": "SCBA + pakaian FR antistatis, alat tanpa percikan",
    "Kebakaran Kritis": "jangan masuk, tunggu tim pemadam",
}

def pengumuman(status, p, diagnosis):
    gas = []
    if p["P1"] or p["P2"] or p["P3"]: gas.append("amonia")
    if p["Q1"] or p["Q2"] or p["Q3"]: gas.append("metana")
    if p["R"]: gas.append("api")
    sebab = " dan ".join(gas)
    if status == "RINGAN":
        return "Perhatian, kebocoran ringan (" + sebab + "). Gunakan APD: " + APD[diagnosis] + "."
    if status == "SEDANG":
        return "Peringatan, kebocoran sedang (" + sebab + "). Segera keluar lewat pintu lab. APD: " + APD[diagnosis] + "."
    return "Tingkat TINGGI, " + sebab + " di lab! Tinggalkan gedung sekarang lewat tangga darurat. Jangan gunakan lift."

def tekan(pin):
    return digitalRead(pin) > 0

def loop():
    mode = tekan(PIN_MODE)
    gangguan = 1 if tekan(PIN_GANGGUAN) else 0
    man = STATE["man"]
    lab = STATE["lab"]
    terhubung = lab is not None and (STATE["tick"] - STATE["terakhir"]) <= 6

    # Tombol D1-D4 langsung dibaca kapan saja (tidak terkunci oleh D0)
    man["pintu"] = 1 if tekan(PIN_BTN_PINTU) else 0
    man["alarm"] = 1 if tekan(PIN_BTN_ALARM) else 0
    man["spr"]   = 1 if tekan(PIN_BTN_SPR) else 0
    man["kipas"] = 1 if tekan(PIN_BTN_KIPAS) else 0

    status = "-"
    gagal = []
    perlu = []
    diag = "-"
    p = None
    if terhubung:
        amonia, metana, api = lab[0], lab[1], lab[2]
        pwm_cmd, pwm_nyata, mask_cmd, mask_nyata = lab[3], lab[4], lab[5], lab[6]
        status, p = logika_proposisi(amonia, metana, api)
        diag = decision_tree(ppm_amonia(amonia), ppm_metana(metana), api)

        if (mask_cmd & 1) and not (mask_nyata & 1): gagal.append("PINTU LAB"); perlu.append("pintu")
        if (mask_cmd & 2) and not (mask_nyata & 2): gagal.append("PINTU TANGGA DARURAT"); perlu.append("pintu")
        if (mask_cmd & 4) and not (mask_nyata & 4): gagal.append("ALARM"); perlu.append("alarm")
        if (mask_cmd & 8) and not (mask_nyata & 8): gagal.append("SPRINKLER"); perlu.append("spr")
        if pwm_nyata < pwm_cmd - 100:
            gagal.append("KIPAS (perintah %d, terukur %d)" % (pwm_cmd, pwm_nyata)); perlu.append("kipas")

        hijau = status == "NORMAL" or (status == "RINGAN" and not p["P1"])
        oranye = status == "SEDANG" or (status == "RINGAN" and p["P1"])
        digitalWrite(PIN_LED_HIJAU, HIGH if hijau else LOW)
        digitalWrite(PIN_LED_ORANYE, HIGH if oranye else LOW)
        digitalWrite(PIN_LED_MERAH, HIGH if status == "TINGGI" else LOW)
        digitalWrite(PIN_SPEAKER, HIGH if (status == "SEDANG" or status == "TINGGI") else LOW)
    else:
        for pin in [PIN_LED_HIJAU, PIN_LED_ORANYE, PIN_LED_MERAH, PIN_SPEAKER]:
            digitalWrite(pin, LOW)

    konfirm = []
    if len(gagal) > 0 and tuple(gagal) == STATE["gagal_prev"]:
        konfirm = gagal
    STATE["gagal_prev"] = tuple(gagal)
    gagal = konfirm

    net_kirim("C|%d|%d|%d|%d|%d" % (gangguan, man["pintu"], man["alarm"], man["spr"], man["kipas"]))

    kunci = (terhubung, status, tuple(gagal), mode, gangguan, man["pintu"], man["alarm"], man["spr"], man["kipas"])
    if kunci != STATE["kunci"]:
        STATE["kunci"] = kunci
        print("==========================================================")
        print("PIN PANEL    | D0=%d | D1(Pintu)=%d | D2(Alarm)=%d | D3(Spr)=%d | D4(Kipas)=%d | D5(Gangguan)=%d" % (
            1 if mode else 0, man["pintu"], man["alarm"], man["spr"], man["kipas"], gangguan
        ))
        if not terhubung:
            print("CONTROL ROOM | menunggu data dari lab (pastikan kedua board sudah di-Run)")
        else:
            print("CONTROL ROOM | STATUS " + status + " | diagnosis Decision Tree: " + diag)
            print("             | Amonia:%d (%.1f ppm) Metana:%d (%d ppm) Api:%d" % (
                amonia, ppm_amonia(amonia), metana, ppm_metana(metana), api))
            if status != "NORMAL":
                print("SPEAKER      | " + pengumuman(status, p, diag))
            if len(gagal) > 0:
                print("!! PERINGATAN | tidak sesuai perintah: " + ", ".join(gagal))
            if man["pintu"] or man["alarm"] or man["spr"] or man["kipas"]:
                print("OVERRIDE AKTIF | pintu=%d alarm=%d sprinkler=%d kipas=%d" % (man["pintu"], man["alarm"], man["spr"], man["kipas"]))

    STATE["tick"] = STATE["tick"] + 1
    delay(500)

if __name__ == "__main__":
    setup()
    while True:
        loop()
