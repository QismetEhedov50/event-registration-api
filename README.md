# Event Registration API

Tədbirlərə qeydiyyat üçün kiçik REST API. Python, FastAPI və SQLite ilə yazılıb.

SQLite-ı ona görə seçdim ki, ayrıca baza serveri qurmaq lazım olmasın: layihəni yükləyən hər kəs onu bir neçə əmrlə işə sala bilir. Bazaya ORM olmadan, Python-un öz `sqlite3` modulu ilə müraciət edirəm. Belə olanda tranzaksiyalar və kilidlər kodda açıq görünür.

## Struktur

```
event-registration-api/
├── app/
│   ├── main.py        # endpoint-lər və xəta cavabları
│   ├── database.py    # bazaya qoşulma və cədvəllər
│   └── schemas.py     # gələn məlumatın yoxlanması
├── tests/
│   └── test_api.py
├── requirements.txt
└── requirements-dev.txt
```

## İşə salmaq

Python **3.11 və ya daha yeni** versiya lazımdır.

```bash
git clone https://github.com/QismetEhedov50/event-registration-api.git
cd event-registration-api

python -m venv .venv
```

Virtual mühiti aktivləşdirin:

| Sistem / terminal | Əmr |
|---|---|
| macOS, Linux | `source .venv/bin/activate` |
| Windows, Git Bash | `source .venv/Scripts/activate` |
| Windows, PowerShell | `.venv\Scripts\Activate.ps1` |

Sonra:

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Server `http://127.0.0.1:8000` ünvanında işə düşür. `events.db` faylı ilk işə salınmada avtomatik yaranır. Brauzerdə `http://127.0.0.1:8000/docs` açsanız, bütün endpoint-ləri oradan da sınaya bilərsiniz.

> macOS və Linux-da `python` əmri tapılmasa, `python3` yazın.

### Testlər

```bash
pip install -r requirements-dev.txt
pytest
```

## Endpoint-lər

Bütün xətalar eyni formatda qayıdır: `{"error": "..."}`.

> Aşağıdakı `curl` nümunələri bash üçündür (macOS, Linux, Windows-da Git Bash). PowerShell-də dırnaqlar fərqli işlədiyi üçün Windows-da Git Bash və ya `/docs` səhifəsindən istifadə etmək daha rahatdır.

### 1. Tədbir yaratmaq: `POST /events`

```bash
curl -X POST http://127.0.0.1:8000/events \
  -H "Content-Type: application/json" \
  -d '{"name": "Tech Meetup Baku", "date": "2026-12-20", "capacity": 2}'
```

`201 Created`:
```json
{"id": 1, "name": "Tech Meetup Baku", "date": "2026-12-20", "capacity": 2}
```

### 2. Tədbirə qeydiyyat: `POST /events/{id}/registrations`

```bash
curl -X POST http://127.0.0.1:8000/events/1/registrations \
  -H "Content-Type: application/json" \
  -d '{"name": "Aysel Mammadova", "email": "aysel@example.com"}'
```

`201 Created`:
```json
{"id": 1, "event_id": 1, "name": "Aysel Mammadova", "email": "aysel@example.com"}
```

### 3. Tədbir haqqında məlumat: `GET /events/{id}`

```bash
curl http://127.0.0.1:8000/events/1
```

`200 OK`:
```json
{
  "id": 1,
  "name": "Tech Meetup Baku",
  "date": "2026-12-20",
  "capacity": 2,
  "registered_count": 1,
  "available_spots": 1
}
```

### Status kodları

| Kod | Nə vaxt qayıdır |
|-----|-----------------|
| `201` | Tədbir və ya qeydiyyat yaradıldı |
| `200` | Tədbir məlumatı qaytarıldı |
| `404` | Bu ID ilə tədbir yoxdur |
| `409` | Tədbirdə yer qalmayıb və ya bu e-poçt artıq qeydiyyatdan keçib |
| `422` | Göndərilən məlumat səhvdir: `capacity` 0 və ya mənfi, tarix səhv formatda, e-poçt düzgün deyil, ad boşdur |
| `503` | Baza 10 saniyə ərzində boşalmadı, sorğunu təkrar göndərmək lazımdır |

Bir neçə xəta nümunəsi:
```json
{"error": "Event is full, no spots left"}
{"error": "This email is already registered for this event"}
{"error": "Event with id 99 not found"}
{"error": "Invalid field 'capacity': Input should be greater than 0"}
```

## Bəzi qərarlar haqqında

- E-poçtu kiçik hərflərə çevirirəm ki, `Ali@Mail.com` və `ali@mail.com` iki ayrı adam sayılmasın.
- Təkrar qeydiyyatı həm kodda yoxlayıram, həm də bazada `UNIQUE (event_id, email)` qaydası qoymuşam. Kodda nəyisə gözdən qaçırsam belə, baza təkrar yazmağa icazə verməyəcək.
- Qeydiyyat sayını ayrıca sütunda saxlamıram, hər dəfə `COUNT(*)` ilə hesablayıram. Bu ölçüdə sürət fərqi hiss olunmur, sayğacın real məlumatdan fərqlənmə riski isə ümumiyyətlə yoxdur.

## Suallara cavablar

### İki nəfər son boş yerə eyni anda yazılmağa çalışsa, nə olar?

Heç bir tədbir görməsəydim, iki sorğu eyni anda "1 yer var" görüb ikisi də yazıla bilərdi və tutum aşılardı. Bu, klassik *race condition*-dur: yoxlama ilə yazma arasında kiçik bir boşluq var və başqa sorğu ora girə bilir. Mən qeydiyyatı `BEGIN IMMEDIATE` tranzaksiyası daxilində edirəm. Birinci sorğu yazma kilidini götürür, ikinci sorğu isə o bitənə qədər gözləyir. İkinci sorğu növbəsi çatanda yerin artıq dolduğunu görür və `409` alır. Bunu testlə də yoxlamışam: 1 yerlik tədbirə eyni anda 20 sorğu göndərəndə yalnız biri keçir (`test_last_spot_race_condition`).

### 100 000 nəfərlik tədbirə hamı bir dəqiqədə yazılmağa çalışsa, ilk nə problem yaranar?

Bu, saniyədə təxminən 1700 sorğu deməkdir və ilk darboğaz verilənlər bazası olar. SQLite eyni anda yalnız bir yazmaya icazə verir, mənim kodum da düzgünlük naminə qeydiyyatları növbəyə düzür. Növbə uzandıqca sorğular gözləmə müddətini aşıb `503` alacaq, insanlar təkrar-təkrar yoxlayacaq və yük daha da artacaq. Əvvəlcə PostgreSQL-ə keçərdim və yoxlama ilə yazmanı tək atomik sorğu ilə edərdim (`UPDATE events SET registered = registered + 1 WHERE id = ? AND registered < capacity`), API-ni də bir neçə serverdə işə salardım. Yük bundan da çox olsa, boş yerlərin sayını Redis-də saxlayıb atomik azaldardım, sorğuları isə növbəyə yığıb istifadəçiyə dərhal "sorğunuz qəbul olundu" cavabını verərdim.
