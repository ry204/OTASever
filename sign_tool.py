import hashlib
from Crypto.PublicKey import RSA
from Crypto.Signature import pkcs1_15

# Đoạn Private Key bạn cung cấp trong đề bài
PRIVATE_KEY_STR = """-----BEGIN PRIVATE KEY-----
MIIEvAIBADANBgkqhkiG9w0BAQEFAASCBKYwggSiAgEAAoIBAQCx4yN3+WZUdnIP
VQUQw6s6YUCXdsWTUoGL7W3Dddd9Dsgc33ma/dENel3YkU2RsXUKGUm6R3a+ti9u
0uXu32m1gZDPCzoLUoFZlobNwPZRpfigw5edqOdAeAcltGBYuAmvdhRnfeguuST+
WfyAKaLL0xAXjm/wPI2l0G+liCg7OBan9IQSNYrAZ7xzhFAPgjJQvBhGSQt3elIk
XsYu7VFji8eq9guM2ovYU1r2+vyMByQ4PFouv9eTbrRuOQhtDgrwOQkSR+DIo5+6
rjDbsP80tUbJpOlYNq/RcjH5/0GrtyuDuLb+gXropL46duTbm9x2OLglGNJp9yX/
0SuTT67rAgMBAAECggEANcWNyq3ij2SQfO77zYIAR/Du5/oYpjxZ+ZTHSb7c6Son
NocdCMtxvou/Q4BEvOYyFV/oh/0jOWnz86GfrLHvD9U/Ez73CEYj4JNeY2LRcoPj
oKEPOzK72KKPsoeQWjEjiFz+tPv7y+fedV55M7qiQc+mvSAq2SlMvhNANH7wflmn
3We4XxjgpMoOIUICuXNO0AwJ7zTMCWrwHkwwL82b3SteVvazSlJ9Y09EpvrWPFw7
5lPrJcdlbnrou2MJWh9tEBm0nd5jjA6Bw4tFEenVWNU7X4XRTkGqpQN/Erdifw5Q
EQdi2MhKdRGu9pUEpNjefvGUJ8B2M8WDcaYdUptwDQKBgQDsNnsDQ33C5IvfJIo1
eH0S5qnAsntQ6pDIjboJMCG7eE18bAvrTWTAyC24EA6MUmIO0ffB+8CwpWu128aa
Blh43kCe0wi24xy7dDn5xRrT3uWkVfkyiBboTRkBDE4EhPRyAPlMDGepLlzpClc5
CkLgV0AQ/cnd4iGyMlQFqOW1bwKBgQDAyeHkvTRrxXfYiTxovSdZ0bYnVbBdpEu1
cbUL7PitIw8OSvOHvKl68lBEmOrb6xICi3r/kdjKAY1vrah+41/59bZEylgDvMGE
RGy5pCqFoOv24JdvP1+wRg3QO8vN/kvmtylowneK6HUFqb/9kR3O/eU1uPmhAN55
1DOJKeK4RQKBgFqi8QKolAoDXjRKNgocaImnHn3FPpIm31VFJJw/7sGbgMf8QXqR
YNakOP7Gkn5/YgbjxFiXvDFL2A+Y/BS/2JTQWyVWPqLGdJDtIQ3Y9tlTTvSG1K7y
DzAl3TFMwmbziURxYTcwD1qYYqg9AojtignBEOE0MJBGI73Xl+vwCexbAoGAfuOh
gYsiuJhVBDl3gDyXbN/Bs2wL0+ZySi9YCUxkdJhxrWeZmEqNhjV8rVm0oyC6TuB9
CT92X6bb75huIW4IWp3l5KsFeRhAioz6vskVj7RV+rziDz+3/G5vYxIoVyG71VPS
tnfgdJYBh8OtcPiVlQq5VT21V8oZpDgN34apCb0CgYBgWsWm2aPnJ0Os1+huA8YZ
wFmnPYgHhARyN397modTcIAdhjyOnCjmEiQklarHfEaYTw9G4b7ROCAguj+udULx
qCXHtZXNl0jAHwe3fCsMdWzv+hqyETk553L5NxHkUIWZlcOSNVtKZiIgGvftOn1P
1rsbmWLq5XHUjUCoEx73Fg==
-----END PRIVATE KEY-----"""

def sign_firmware(firmware_path, output_sig_path):
    # Cần cài đặt thư viện này qua lệnh: pip install pycryptodome
    key = RSA.import_key(PRIVATE_KEY_STR)
    
    # 1. Tính SHA256 của file binary
    with open(firmware_path, 'rb') as f:
        firmware_data = f.read()
    h = hashlib.sha256(firmware_data)
    
    # 2. Ký bằng Private Key
    signature = pkcs1_15.new(key).sign(h)
    
    # 3. Xuất ra file .sig
    with open(output_sig_path, 'wb') as f:
        f.write(signature)
    print(f"[SUCCESS] Đã tạo thành công chữ ký tại: {output_sig_path}")

# Ví dụ chạy thử: sign_firmware('firmware.bin', 'firmware.bin.sig')