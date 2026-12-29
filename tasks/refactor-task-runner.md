# Rencana: refactor `resources/data.py` menjadi package `task_runner`

## Tujuan

Mengubah skrip penjadwal 23 baris menjadi package Python modular dengan pengelolaan user dan kuota, model data task, executor yang bisa diperluas, scheduler sederhana, dan logging. Bagian wajib harus selesai dan terverifikasi sendiri sebelum bagian opsional dimulai.

## Temuan

- Root repo: `/Users/rickycahyadi/Desktop/Python_AI`. Satu-satunya kode adalah `resources/data.py`. Belum ada commit, test, atau konfigurasi proyek.
- `resources/data.py:3-12`: `alice` (kuota 3) punya dua task dan `bob` (kuota 5) punya satu, semuanya pukul `12:00`.
- `resources/data.py:15-17`: waktu dicocokkan sebagai string `HH:MM` lokal tanpa tanggal, jadi task berlaku setiap hari.
- `resources/data.py:19-23`: kuota dicek sebelum eksekusi, dan `executed` bertambah setelah teks eksekusi dicetak. Tidak ada reset.
- `run()` tidak pernah dipanggil. Menjalankan file itu langsung tidak menghasilkan output.
- Hasil uji dengan jam dipalsukan ke 12:00:
  - Panggilan pertama menjalankan sync (alice), backup (bob), delete (alice), sesuai urutan daftar.
  - Panggilan kedua pada menit yang sama menjalankan sync dan backup lagi, lalu mencetak `alice has exceeded quota.`
- `python3` adalah 3.15.2 dan `pytest` tidak terpasang. Gunakan `unittest`; tidak ada dependensi yang perlu dipasang.

## Pendekatan

Buat package `task_runner/` di root dengan pustaka standar saja. Setiap tanggung jawab mendapat satu modul. Executor memakai registry `nama action -> callable`, sehingga action baru cukup didaftarkan. Waktu disuntikkan sebagai argumen agar test tidak bergantung pada jam asli.

`resources/data.py` tidak diubah atau dihapus; file itu menjadi acuan perilaku lama.

```text
task_runner/
  __init__.py      # docstring singkat saja
  users.py         # QuotaPeriod, User, UserManager
  tasks.py         # Task
  executor.py      # ExecutionStatus, TaskExecutor, simulate_action
  scheduler.py     # TaskSchedule, Scheduler
  config.py        # DEFAULT_CONFIG, build_scheduler
  __main__.py      # CLI dan konfigurasi logging
tests/
  test_users.py
  test_tasks.py
  test_executor.py
  test_scheduler.py
  test_config.py
```

## Keputusan perilaku

| Situasi | Perilaku yang ditetapkan | Status |
|---|---|---|
| Waktu task | `HH:MM` waktu lokal, berulang setiap hari | Dipertahankan |
| Kuota habis | Task dilewati, task berikutnya tetap diproses | Dipertahankan |
| Eksekusi gagal (handler melempar `Exception`) | Kuota tidak berkurang | Dipertahankan: penambahan terjadi setelah eksekusi |
| Setelah kegagalan | Log ERROR dengan traceback, lanjut ke task berikutnya, tanpa retry | Asumsi |
| Reset kuota | Per user, default harian. `executed` kembali ke 0 pada eksekusi pertama di periode baru | Berubah: dulu tidak ada reset. Keputusan pengguna |
| Pilihan periode | `daily` (pukul 00:00), `weekly` (Senin 00:00), `monthly` (tanggal 1, 00:00), `never` (perilaku lama), semuanya waktu lokal | Baru |
| Sisa kuota | Hangus saat periode berganti | Asumsi |
| Jam sistem mundur ke periode sebelumnya | Kuota tidak di-reset | Asumsi |
| Restart proses | Hitungan hidup di memori dan kembali ke konfigurasi | Dipertahankan |
| "Simultaneously" | Satu user boleh punya banyak task, termasuk pada menit yang sama. Semua diproses dalam satu tick, berurutan sesuai daftar | Dipertahankan; konkurensi hanya di bagian opsional |
| User tidak dikenal | Log ERROR, lewati, lanjutkan | Berubah: dulu `KeyError` menghentikan loop |
| Action tidak dikenal | Log ERROR, lewati, kuota tidak berkurang | Berubah: dulu action apa pun dicetak |
| Task yang sama terpicu dua kali pada menit dan tanggal yang sama | Hanya diproses sekali, apa pun hasilnya | Berubah: dulu berjalan lagi. Perlu karena scheduler melakukan polling |
| Dua entri task yang isinya identik | Dianggap dua task terpisah, keduanya berjalan | Dipertahankan |
| Menit yang terlewat (proses mati atau handler lama) | Tidak dikejar | Dipertahankan |
| Format waktu salah, misalnya `9:00` atau `25:00` | `ValueError` saat konfigurasi dimuat | Berubah: dulu diam-diam tidak pernah cocok |
| Output | Modul `logging`, ke stderr. Teks pesan eksekusi dan kuota tetap sama | Berubah sesuai kebutuhan |

`sync`, `backup`, dan `delete` tetap simulasi. Jangan menulis operasi file, subprocess, atau jaringan untuk action ini.

## Langkah: bagian wajib

Jalankan semua perintah dari root repo. Opsi `-B` mencegah pembuatan `__pycache__`.

### 1. User dan kuota: `task_runner/__init__.py`, `task_runner/users.py`, `tests/test_users.py`

```python
class QuotaPeriod(Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    NEVER = "never"

    def start(self, now: datetime) -> date: ...  # tanggal awal periode

@dataclass
class User:
    name: str
    quota: int
    executed: int = 0
    period: QuotaPeriod = QuotaPeriod.DAILY
    period_start: date | None = None  # diisi UserManager, bukan dari konfigurasi

class UserManager:
    def __init__(self, users: Iterable[User]) -> None: ...
    @classmethod
    def from_dict(cls, data: Mapping[str, Mapping[str, Any]]) -> "UserManager": ...
    def get(self, name: str) -> User | None: ...
    def has_quota(self, name: str, now: datetime) -> bool: ...         # executed < quota
    def record_execution(self, name: str, now: datetime) -> None: ...  # executed += 1
```

- `from_dict` menerima bentuk `users` lama. `quota` wajib, `executed` opsional dengan default 0, dan `period` opsional dengan default `"daily"`. Contoh: `{"alice": {"quota": 3, "period": "weekly"}}`.
- `period` yang tidak dikenal melempar `ValueError` yang menyebut nama user dan nilai yang sah.
- `QuotaPeriod.start` mengembalikan tanggal `now` untuk `DAILY`, hari Senin minggu itu untuk `WEEKLY`, tanggal 1 bulan itu untuk `MONTHLY`, dan `date.min` untuk `NEVER`.
- `has_quota` dan `record_execution` lebih dulu memanggil helper privat yang menyegarkan periode:
  - `period_start` masih `None`: isi dengan awal periode sekarang tanpa mengubah `executed`, sehingga nilai awal dari konfigurasi dihitung pada periode pertama.
  - Awal periode sekarang lebih baru dari `period_start`: set `executed = 0` dan perbarui `period_start`.
  - Selain itu: tidak ada perubahan.
- Reset dilakukan saat kuota diperiksa; tidak perlu timer atau task khusus tengah malam.
- `User` menolak nilai negatif atau bukan integer (termasuk `bool`) dengan `ValueError`. Kuota 0 sah.
- `UserManager` menolak nama duplikat dengan `ValueError`.
- `has_quota` dan `record_execution` melempar `KeyError` untuk user tidak dikenal.
- `from_dict` membuat objek baru dan tidak mengubah dict input.

Test:
- Kuota tersedia, tepat habis, kuota 0, nilai tidak valid, user tidak dikenal, dan input tidak berubah.
- Default `daily`: kuota habis pada 23:59 tersedia lagi pada 00:00 berikutnya.
- `weekly`: tetap habis pada Minggu dan tersedia pada Senin, termasuk minggu yang melewati pergantian tahun.
- `monthly`: tetap habis pada akhir bulan dan tersedia pada tanggal 1, termasuk Desember ke Januari.
- `never`: tetap habis setelah tahun berganti.
- `executed` awal dari konfigurasi berlaku pada periode pertama, lalu di-reset pada periode berikutnya.
- Dua user dengan periode berbeda di-reset secara terpisah.
- `now` yang mundur ke hari sebelumnya tidak me-reset kuota.

Periksa: `python3 -B -m unittest discover -s tests -v`

### 2. Model task: `task_runner/tasks.py`, `tests/test_tasks.py`

```python
@dataclass(frozen=True)
class Task:
    user: str
    time: str
    action: str
    target: str

    @classmethod
    def from_dict(cls, data: Mapping[str, str]) -> "Task": ...
    def is_due(self, now: datetime) -> bool: ...  # now.strftime("%H:%M") == time
```

- Semua field wajib berupa string yang tidak kosong. Validasi waktu dengan `re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value)`.
- `from_dict` melempar `ValueError` yang menyebut nama field jika ada yang kurang atau tidak dikenal.

Test: dict valid, field kurang, field tak dikenal, `9:00`, `24:00`, `12:60`, serta `is_due` pada 11:59, 12:00:59, dan 12:01.

Periksa: perintah test yang sama seperti langkah 1.

### 3. Executor: `task_runner/executor.py`, `tests/test_executor.py`

```python
ActionHandler = Callable[[Task], None]

class ExecutionStatus(Enum):
    SUCCESS = "success"
    QUOTA_EXCEEDED = "quota_exceeded"
    UNKNOWN_USER = "unknown_user"
    UNKNOWN_ACTION = "unknown_action"
    FAILED = "failed"

def simulate_action(task: Task) -> None: ...  # hanya log DEBUG

class TaskExecutor:
    def __init__(
        self, users: UserManager, handlers: Mapping[str, ActionHandler]
    ) -> None: ...
    def register(self, action: str, handler: ActionHandler) -> None: ...
    def execute(self, task: Task, now: datetime) -> ExecutionStatus: ...
```

- Salin `handlers` ke dict internal. `register` menambah atau mengganti handler.
- `now` berasal dari scheduler dan diteruskan ke `has_quota` serta `record_execution`. Dengan begitu satu task selalu dihitung pada periode saat tick dimulai, walaupun selesai setelah tengah malam.
- Urutan `execute`: cek user, cek kuota, cek action, log mulai, panggil handler, `record_execution`, log selesai.
- Tangkap `Exception`, bukan `BaseException`, agar Ctrl+C tetap bekerja.
- Gunakan `logger = logging.getLogger(__name__)`. Jangan memanggil `basicConfig` di modul ini.

| Kejadian | Level | Pesan |
|---|---|---|
| Mulai | INFO | `Executing {action} on {target} for {user}` |
| Selesai | INFO | `Completed {action} on {target} for {user}` |
| Kuota habis | WARNING | `{user} has exceeded quota.` |
| User tak dikenal | ERROR | `Unknown user: {user}` |
| Action tak dikenal | ERROR | `Unknown action: {action}` |
| Handler gagal | ERROR (`logger.exception`) | `Failed {action} on {target} for {user}` |

Test dengan `assertLogs`: kelima status beserta level lognya, `executed` hanya bertambah pada `SUCCESS`, handler tidak dipanggil saat kuota habis, dan handler kustom lewat `register` berjalan tanpa mengubah kelas.

Periksa: perintah test yang sama seperti langkah 1.

### 4. Scheduler: `task_runner/scheduler.py`, `tests/test_scheduler.py`

```python
class TaskSchedule:
    def __init__(self, tasks: Iterable[Task]) -> None: ...
    def claim_due(self, now: datetime) -> list[Task]: ...

class Scheduler:
    def __init__(
        self,
        schedule: TaskSchedule,
        executor: TaskExecutor,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None: ...
    def tick(self, now: datetime | None = None) -> list[ExecutionStatus]: ...
    def run_forever(
        self, poll_seconds: float = 1.0, sleep: Callable[[float], None] = time.sleep
    ) -> None: ...
```

- `TaskSchedule` menyimpan menit klaim terakhir per indeks task: `now.replace(second=0, microsecond=0)`. Indeks dipakai agar entri identik tetap terpisah.
- `claim_due` menandai task sebelum dieksekusi dan mengembalikannya sesuai urutan daftar.
- `tick` memakai `clock()` jika `now` bernilai `None`, lalu memakai nilai `now` yang sama untuk `claim_due` dan setiap `execute`.
- `run_forever` mengulang `tick()` lalu `sleep(poll_seconds)`.

Test:
- Dua task milik satu user pada menit yang sama berjalan dalam satu tick, sesuai urutan.
- Tick kedua pada menit yang sama menghasilkan `[]`; tanggal berikutnya pada jam yang sama berjalan lagi.
- Dua entri identik sama-sama berjalan.
- Task pertama gagal atau usernya tidak dikenal, task berikutnya tetap berjalan.
- Kuota yang habis hari ini tersedia lagi pada tick hari berikutnya untuk user `daily`, dan tetap habis untuk user `never`.
- `run_forever` memanggil `tick` lalu `sleep`; hentikan loop dengan `sleep` palsu yang melempar `KeyboardInterrupt`.

Periksa: perintah test yang sama seperti langkah 1.

### 5. Konfigurasi dan CLI: `task_runner/config.py`, `task_runner/__main__.py`, `tests/test_config.py`

```python
DEFAULT_CONFIG: dict[str, Any] = {"users": {...}, "tasks": [...]}

def build_scheduler(config: Mapping[str, Any]) -> Scheduler: ...
```

- Salin data dari `resources/data.py:3-12` ke `DEFAULT_CONFIG` tanpa mengubah nilainya. Jangan menambahkan `period`; default harian berlaku otomatis.
- `build_scheduler` merangkai semua komponen dan mendaftarkan `sync`, `backup`, dan `delete` ke `simulate_action`.
- `python3 -m task_runner` menjalankan `run_forever()`. Opsi `--once` menjalankan satu tick lalu keluar.
- Di `__main__.py`, panggil `logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")`. Tangani `KeyboardInterrupt` sebagai penghentian normal tanpa traceback.

Test: konfigurasi default pada 12:00 menghasilkan tiga `SUCCESS` dan urutan log sync, backup, delete; konfigurasi kustom lewat dict bekerja; dua scheduler dari konfigurasi yang sama tidak berbagi hitungan kuota.

Periksa: perintah pada bagian berikut.

## Kriteria selesai: bagian wajib

1. Semua test lulus:

   ```bash
   python3 -B -m unittest discover -s tests -v
   ```

2. Simulasi pukul 12:00 selama tiga hari, dengan reset harian lalu tanpa reset:

   ```bash
   python3 -B -c "
   import copy
   from datetime import datetime
   from task_runner.config import DEFAULT_CONFIG, build_scheduler
   for period in ('daily', 'never'):
       config = copy.deepcopy(DEFAULT_CONFIG)
       if period != 'daily':
           for user in config['users'].values():
               user['period'] = period
       s = build_scheduler(config)
       for day in (1, 1, 2, 3):
           print(period, day, [r.value for r in s.tick(datetime(2026, 1, day, 12, 0))])
   "
   ```

   Hasil stdout yang diharapkan (log WARNING muncul di stderr):

   ```text
   daily 1 ['success', 'success', 'success']
   daily 1 []
   daily 2 ['success', 'success', 'success']
   daily 3 ['success', 'success', 'success']
   never 1 ['success', 'success', 'success']
   never 1 []
   never 2 ['success', 'success', 'quota_exceeded']
   never 3 ['quota_exceeded', 'success', 'quota_exceeded']
   ```

3. `python3 -B -m task_runner --once` keluar dengan kode 0. Tidak ada log task jika jam saat itu bukan 12:00; itu normal.
4. `grep -rn "print(" task_runner` tidak menemukan apa pun.
5. `resources/data.py` tidak berubah.

Berhenti di sini dan pastikan kelima kriteria terpenuhi sebelum mengerjakan bagian opsional.

## Langkah: bagian opsional

Kerjakan hanya jika waktu tersedia. Kedua langkah berdiri sendiri.

### O1. Strategi action berbasis OOP: `task_runner/strategies.py`, `tests/test_strategies.py`

```python
class ActionStrategy(ABC):
    @abstractmethod
    def execute(self, task: Task) -> None: ...
    def __call__(self, task: Task) -> None:
        self.execute(task)

class SyncStrategy(ActionStrategy): ...
class BackupStrategy(ActionStrategy): ...
class DeleteStrategy(ActionStrategy): ...
```

- Setiap strategi hanya menulis log DEBUG simulasi yang khas untuk action-nya.
- `__call__` membuat instance strategi cocok dengan `ActionHandler`, jadi `TaskExecutor` tidak berubah.
- Ganti handler di `build_scheduler` dengan instance strategi, lalu hapus `simulate_action` jika sudah tidak dipakai.

Periksa: strategi kustom bisa didaftarkan, `ActionStrategy` tidak bisa diinstansiasi, dan semua kriteria wajib tetap lulus.

### O2. Versi async: `task_runner/async_runner.py`, `tests/test_async_runner.py`

```python
AsyncActionHandler = Callable[[Task], Awaitable[None]]

class AsyncTaskExecutor:
    def __init__(
        self, users: UserManager, handlers: Mapping[str, AsyncActionHandler]
    ) -> None: ...
    async def execute(self, task: Task, now: datetime) -> ExecutionStatus: ...

class AsyncScheduler:
    def __init__(
        self,
        schedule: TaskSchedule,
        executor: AsyncTaskExecutor,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None: ...
    async def tick(self, now: datetime | None = None) -> list[ExecutionStatus]: ...
    async def run_forever(self, poll_seconds: float = 1.0) -> None: ...
```

- `tick` menjalankan task yang jatuh tempo dengan `asyncio.gather`; urutan hasil tetap sesuai daftar.
- Pesan log, status, dan urutan pengecekan sama dengan versi sync.
- Pesan kuota sebelum `await`: panggil `record_execution` tepat setelah semua pengecekan lolos. Tanpa ini, beberapa task milik satu user bisa melewati batas kuota bersama-sama.
- Tambahkan `UserManager.release_execution(name: str, now: datetime) -> None` untuk mengembalikan kuota jika handler gagal atau dibatalkan. `now` adalah waktu saat kuota dipesan; kurangi `executed` hanya jika awal periodenya masih sama dengan `period_start`, agar pesanan dari periode lama tidak mengurangi hitungan periode baru. Pada `asyncio.CancelledError`, kembalikan kuota lalu lempar ulang.
- Konsekuensi yang diterima: task bisa ditolak karena kuota sedang dipesan task lain yang kemudian gagal.
- Versi sync tetap menjadi default CLI. Jangan menambah opsi CLI untuk async.

Test dengan `unittest.IsolatedAsyncioTestCase`:
- Dua task satu user terbukti tumpang tindih: masing-masing handler menunggu `asyncio.Event` yang diset oleh handler lain, dibatasi `asyncio.wait_for`.
- Kuota 1 dengan dua task bersamaan menghasilkan tepat satu `SUCCESS` dan satu `QUOTA_EXCEEDED`.
- Kegagalan dan pembatalan mengembalikan kuota.
- `release_execution` untuk pesanan dari periode sebelumnya tidak mengubah hitungan periode baru.

Periksa: `python3 -B -m unittest discover -s tests -v`

## Asumsi, risiko, dan pertanyaan

- **Asumsi:** "task parameters" berarti empat field yang sudah ada (`user`, `time`, `action`, `target`), dikonfigurasi lewat dict. Pembacaan file JSON/YAML tidak termasuk.
- **Risiko:** handler sync yang berjalan lebih dari satu menit dapat membuat task pada menit berikutnya terlewat. Action saat ini hanya simulasi, jadi belum berdampak.
- **Risiko:** hitungan kuota hilang saat proses dimulai ulang, sehingga kuota kembali penuh di tengah periode. Dampaknya kecil untuk `daily`, tetapi besar untuk `weekly` dan `monthly`. Penyimpanan ke file atau database tidak termasuk rencana ini.
- Jangan membuat commit kecuali diminta.
