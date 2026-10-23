# TezLink MVP API

FastAPI + SQLite asosidagi tezkor backend. Ushbu versiya `dispatcher` va `driver` rollari uchun minimal MVP bo'lib, chaqiruvlarni yaratish, joylashuvni yuborish, brigada ma'lumotini yangilash va marshrutni kuzatish funksiyalarini taqdim etadi.

## Ishga tushirish

```bash
python -m pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Agar `BASE_URL`, `DISPATCHER_PIN` yoki `DRIVER_PIN` kerak bo'lsa, ularni environment ichida kiritib qo'ying:

```bash
export BASE_URL="http://127.0.0.1:8000"
export DISPATCHER_PIN="1234"
export DRIVER_PIN="5678"
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

## Curl misollar

### 1) Dispatcher chaqiruv yaratish

```bash
curl -X POST http://127.0.0.1:8000/api/calls \
  -H 'Content-Type: application/json' \
  -H 'X-Role-Pin: 1234' \
  -d '{"phone":"+998901234567","address_text":"Toshkent, Chilonzor"}'
```

### 2) Chaqiruvlarni ko'rish

```bash
curl -H 'X-Role-Pin: 1234' http://127.0.0.1:8000/api/calls
```

### 3) Public token orqali lokatsiya yuborish

```bash
curl -X POST http://127.0.0.1:8000/api/p/<token>/location \
  -H 'Content-Type: application/json' \
  -d '{"lat":41.311081,"lng":69.240562,"accuracy":12}'
```

### 4) Public statusni ko'rish

```bash
curl http://127.0.0.1:8000/api/p/<token>/status
```

### 5) Haydovchi PIN kodini tekshirish

Haydovchi paneli avval PIN kodni alohida tasdiqlaydi; bu so'rov brigada yaratmaydi.

```bash
curl -X POST http://127.0.0.1:8000/api/brigades/auth \
  -H 'X-Role-Pin: 5678'
```

### 6) Brigada login

```bash
curl -X POST http://127.0.0.1:8000/api/brigades/login \
  -H 'Content-Type: application/json' \
  -H 'X-Role-Pin: 5678' \
  -d '{"name":"Brigade-1"}'
```

### 7) Brigada ping

```bash
curl -X POST http://127.0.0.1:8000/api/brigades/1/ping \
  -H 'Content-Type: application/json' \
  -H 'X-Role-Pin: 5678' \
  -d '{"lat":41.299999,"lng":69.250000}'
```

### 8) Chaqiruvni dispatch qilish

```bash
curl -X POST http://127.0.0.1:8000/api/calls/1/dispatch \
  -H 'Content-Type: application/json' \
  -H 'X-Role-Pin: 1234' \
  -d '{"brigade_id":1}'
```

### 9) Chaqiruvni qabul qilish

```bash
curl -X POST http://127.0.0.1:8000/api/calls/1/accept \
  -H 'X-Role-Pin: 5678'
```

### 10) Driver lokatsiyasi yangilash

```bash
curl -X POST http://127.0.0.1:8000/api/calls/1/driver-location \
  -H 'Content-Type: application/json' \
  -H 'X-Role-Pin: 5678' \
  -d '{"lat":41.301,"lng":69.245}'
```

### 11) Chaqiruvni yetib kelgan deb belgilash

```bash
curl -X POST http://127.0.0.1:8000/api/calls/1/arrive \
  -H 'X-Role-Pin: 5678'
```

### 12) Chaqiruvni yopish

```bash
curl -X POST http://127.0.0.1:8000/api/calls/1/close \
  -H 'X-Role-Pin: 5678'
```

## Veb sahifalar

- `/` — bosh sahifa, bo'lim tanlash va chaqiruv tokenini kuzatish
- `/d` — PIN bilan himoyalangan dispatcher paneli
- `/b` — avval haydovchi PIN kodi, so'ng brigada nomi bilan kirish
- `/p/{token}` — token orqali chaqiruv holatini va xaritadagi joylashuvni kuzatish

Barcha sahifalar `static/` papkasi ichida mavjud.
