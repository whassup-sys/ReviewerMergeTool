# ReviewerMergeTool — 프로젝트 1-pager

> 향후 세션에서 모든 소스를 다시 읽지 않고도 설계 방향성과 룰을 파악할 수 있는 단일 진입점.
> **코드/규칙이 바뀌면 이 문서도 반드시 동기화할 것.**

---

## 1. 한 줄 요약

Excel `NpcData.xlsx` 다중 작업자 3-way merge GUI 툴. **팀별 작업자 폴더**에서 파일 자동 검출 → 충돌은 GUI에서 팀장이 선택 → 마스터·워커 일괄 재배포. Python 3.12 + Tkinter + openpyxl, PyInstaller로 단일 `.exe` 배포.

---

## 2. 절대 규칙 (어기면 데이터 무결성/명세 위반)

- **데이터 식별은 (Alias, FieldName) 키만 사용**. 행 번호/컬럼 letter 신뢰 금지. Alias/Field 이름 모두 `strip()` 후 비교.
- **`Sheet1`만 머지**. 나머지 3개 시트(`원형 데이터`, `Def`, `Faction 우호도 가이드`)는 마스터 본을 통째 보존.
- **No validation**: XML 스키마 타입 검사/유효성 체크 안함. 사용자 입력 텍스트 그대로 신뢰.
- **No JSON extraction**: Excel 간 머지만. JSON 출력 기능 추가 금지.
- **서식 보존 필수**: `openpyxl.load_workbook(path, data_only=False)` 사용. `read_only=True` 절대 금지(스타일 손실). 쓰기는 마스터 wb를 mutate-in-place 후 save.
- **머지 엔진은 openpyxl import 금지** (`src/merge_engine.py`는 순수 dict 로직, 단위테스트 가능 유지).
- **타 팀 폴더 완전 격리**: 선택된 팀의 폴더 외에는 절대 읽기/쓰기 금지.

---

## 3. 폴더 구조 (운영 환경)

```
E:\LLL\ws\<branch>\lll\Content\DataTableExcel\        # data_table_root
├── NpcData.xlsx                                       # 전역 마스터 (단 하나)
├── NpcData_PVE\                                       # PVE 팀 폴더
│   ├── 재덕.xlsx                                       # 작업자 파일 (파일명 = 작업자 이름)
│   ├── 지원.xlsx
│   └── 태준.xlsx
├── NpcData_CORE\                                      # CORE 팀 폴더
│   └── ...
└── NpcData_<TEAM>\                                    # 추가 팀
```

- **팀 폴더 명명 규칙**: `NpcData_<TEAM>`. 이 패턴의 서브폴더가 자동으로 팀 드롭다운에 노출됨.
- **작업자 검출**: 팀 폴더 내 모든 `.xlsx` 파일이 작업자로 인식됨. **단**, 다음은 자동 제외:
  - `*.merged.xlsx` (머지 산출물)
  - `*.bak.*` 또는 `*.bak.*.xlsx` (백업)
  - `~$*.xlsx` (Excel 잠금 파일)
- **작업자 이름** = 파일명 (확장자 제외). 예: `재덕.xlsx` → "재덕".

---

## 4. 4가지 머지 케이스

| Case | 조건 | 처리 |
|---|---|---|
| A | 1명만 (Alias, Field) 수정 | auto_apply (자동 적용) |
| B | N명이 동일 값으로 수정 | auto_apply |
| C | N명이 서로 다른 값으로 수정 | UI 충돌 해결 (라디오 + 직접 입력) |
| D | 마스터에 없는 Alias가 워커에 존재 | 신규 행 추가 (다중 워커가 같은 신규 Alias를 다른 값으로 추가하면 D + 필드별 C) |

---

## 5. 값 정규화 규칙

```python
def _norm(v) -> str:
    return "" if v is None else str(v).strip()
```

- `None == "" == "   "` (의미 없는 conflict 제거)
- `5 == "5"` (Excel 타입 캐스팅으로 인한 false-positive 차단)
- Alias도 동일 정규화: `"NPC_A " == "NPC_A"`

---

## 6. 파일/모듈 책임 매트릭스

| 모듈 | 책임 | 의존 |
|---|---|---|
| `src/merge_engine.py` | 순수 diff/classify 로직 (Case A/B/C/D 분류) | dataclass만 (openpyxl 금지) |
| `src/sheet_model.py` | Workbook을 (Alias,Field)→str dict로 인덱싱 | openpyxl |
| `src/excel_io.py` | load/save/distribute, 신규 행 스타일 복사 | openpyxl, shutil |
| `src/team_discovery.py` | `NpcData_*` 폴더 스캔, 작업자 `.xlsx` 검출 | pathlib |
| `src/settings.py` | settings.json atomic R/W (data_table_root, 마지막 팀) | stdlib |
| `src/gui/file_picker_view.py` | Tab1: 팀 드롭다운 + 자동 로드 + "분석" | Tkinter |
| `src/gui/conflict_view.py` | Tab2: 충돌 라디오 + 직접 입력 | Tkinter |
| `src/gui/distribute_view.py` | Tab3: 머지 파일 생성 + 배포 | Tkinter, excel_io |
| `src/app.py` | Tk root + Notebook(3 tabs) + AppState | 모두 |
| `main.py` | 엔트리 (`from src.app import main; main()`) | src.app |

---

## 7. 데이터 모델 핵심

```python
# src/sheet_model.py
@dataclass
class SheetModel:
    workbook: Workbook                          # 살아있는 wb (쓰기/스타일 접근용)
    sheet_name: str                             # "Sheet1"
    header_to_col: dict[str, int]               # FieldName -> 1-based col
    alias_to_row: dict[str, int]                # Alias -> 1-based row
    values: dict[tuple[str, str], str]          # (Alias, Field) -> 정규화 str
    duplicate_aliases: list[str]
    blank_alias_rows: list[int]

# src/merge_engine.py
@dataclass
class MergeResult:
    auto_apply: list[CellChange]                # Case A + B
    conflicts: list[ConflictCell]               # Case C (+ Case D 내부 필드 충돌)
    new_rows: list[NewRow]                      # Case D
```

---

## 8. 워커→마스터 컬럼/행 미스매치 규칙

- 워커가 컬럼 **삭제** → 무시 (마스터 컬럼 유지)
- 워커가 컬럼 **추가** → 무시 (마스터 전파 안함)
- 워커가 행 **삭제** → 무시 (마스터 행 유지) — `compute_diff`가 `worker.alias_to_row`만 순회하므로 자연 처리됨
- 워커가 행 **삽입/순서 변경** → 무시 (Alias 키 매칭이므로 위치 무관)
- 단일 파일 내 **중복 Alias** → first-wins, 시작 시 경고 다이얼로그
- 빈 Alias 행 → skip, 진단 카운트만 기록

---

## 9. 재배포 = `shutil.copyfile` (patch 아님)

- 마스터 + 선택된 팀 폴더의 모든 워커 파일을 `.bak.{timestamp}`로 백업 후 `NpcData.merged.xlsx`로 통째 덮어쓰기.
- **타 팀 폴더는 절대 건드리지 않음.**
- 이유: redistribute의 의미는 "선택된 팀 모두 동일 baseline에서 시작". patch는 의미 모호 + 버그 표면적 큼.

---

## 10. GUI 흐름

```
Tab1 (파일 선택)
  ├─ DataTableExcel 루트 경로 표시 (Browse... 버튼)
  ├─ 팀 드롭다운 ▼ (NpcData_PVE, NpcData_CORE, ...)
  └─ [선택된 팀] 마스터 + 작업자 파일 자동 미리보기
  └─ [분석] 버튼

Tab2 (충돌 해결, 분석 후 활성)
  ├─ 자동 적용 요약: N건
  ├─ 충돌 Treeview: alias | field | master | resolved
  ├─ Choice 패널: 라디오(마스터/워커1/워커2/...) + "직접 입력" Entry
  └─ 신규 행 Treeview
  └─ [머지 및 전체 배포] (모든 충돌 해결 시에만 활성)

Tab3 (배포, 머지 파일 생성 후 활성)
  ├─ [1단계: 머지 파일 생성] → NpcData.merged.xlsx 작성
  └─ [2단계: 배포] → 백업 + 덮어쓰기, 로그 출력
```

### CLI bootstrap 모드 (P4V 커스텀 툴용)

`ReviewerMergeTool.exe <팀폴더절대경로>` 형태로 실행하면 Tab1을 스킵하고 분석 후 Tab2로 직진.

- argv[1] = 팀 폴더 (예: `E:\...\DataTableExcel\NpcData_PVE`)
- 부모 폴더 = data_table_root, 폴더명 = team. `parent / NpcData.xlsx`를 마스터로 사용.
- `_validate_bootstrap_arg()` (`src/app.py`) 검증 순서: 디렉터리 존재 → (옵션) 화이트리스트 → `NpcData_*` 패턴 → 마스터 존재. 실패 시 `messagebox.showerror` 후 즉시 종료(GUI 진입 안 함).
- 분석 트리거: `root.after(0, lambda: file_picker.run_analysis(root_str, team))`. 버튼 클릭과 같은 코드 경로(`FilePickerView.run_analysis`).
- 0-arg 실행은 기존 GUI 흐름 그대로(화이트리스트 무관).

---

## 11. settings.json 스키마

```json
{
  "data_table_root": "E:\\LLL\\ws\\...\\DataTableExcel",
  "last_team": "NpcData_PVE",
  "enforce_whitelist": false,
  "allowed_team_paths": [
    "E:\\LLL\\ws\\<branch>\\lll\\Content\\DataTableExcel\\NpcData_PVE",
    "E:\\LLL\\ws\\<branch>\\lll\\Content\\DataTableExcel\\NpcData_CORE"
  ]
}
```

- 위치: `Path(sys.argv[0]).resolve().parent / "settings.json"` (.exe 옆 또는 main.py 옆).
- 원자적 쓰기: tempfile + `os.replace`. 분석 성공 시 `data_table_root` / `last_team` 저장.
- `enforce_whitelist`: CLI 부트스트랩 모드에서만 의미. `false`(기본)면 인자로 전달된 팀 폴더를 그대로 수용. `true`면 `allowed_team_paths`에 일치하는 항목이 있을 때만 진행, 없으면 에러로 차단. 0-arg(GUI) 실행은 항상 검사 안 함.
- `allowed_team_paths`: 팀 폴더 절대경로 화이트리스트. 비교는 `os.path.normcase` + `Path.resolve()`로 정규화 (Windows 케이스 무시).

---

## 12. 빌드/배포

```bash
# 개발 환경 셋업 (Python 3.12 또는 3.14 모두 동작 — openpyxl 3.1.5 호환)
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install pyinstaller pytest

# 개발 실행 (GUI 모드)
python main.py

# 개발 실행 (CLI 부트스트랩 모드)
python main.py "E:\...\DataTableExcel\NpcData_PVE"

# 단위테스트
python -m pytest src/tests/

# .exe 빌드
pyinstaller --onefile --windowed --name ReviewerMergeTool main.py
# → dist\ReviewerMergeTool.exe (단독 실행, ~12MB)
```

`--windowed` 필수 (콘솔 창 숨김).

### P4V 커스텀 툴 등록

P4V → Tools → Manage Custom Tools → New
- Application: `<배포 위치>\ReviewerMergeTool.exe`
- Arguments: `%c` (선택 폴더의 클라이언트 로컬 경로)
- "Add to applicable context menu" 체크 → 폴더 우클릭 메뉴에 노출

운영 시 `<exe 옆>/settings.json`의 `enforce_whitelist: true` + `allowed_team_paths`에 허용 팀 폴더 절대경로 등록.

---

## 13. 작업 시 자가 점검 체크리스트

- [ ] (Alias, Field) 키 외의 식별자(행 번호, 컬럼 letter)를 사용하지 않았는가?
- [ ] `merge_engine.py`에 openpyxl import가 추가되지 않았는가?
- [ ] 새 코드에 validation/타입체크가 들어가지 않았는가? (no validation 원칙)
- [ ] Workbook 저장 전 `data_only=False`로 로드했는가?
- [ ] 신규 행 추가 시 `copy_row_style`로 2행 스타일을 복사했는가?
- [ ] 타 팀 폴더를 읽거나 쓰지 않았는가? (팀 격리)
- [ ] 변경한 규칙이 있다면 `CLAUDE.md`도 동기화했는가?

---

## 14. 위험/엣지케이스 요약

| # | 케이스 | 대응 |
|---|---|---|
| 1 | Alias 끝 공백 차이 | `strip()` 정규화 |
| 2 | 워커가 컬럼 삭제 | 무시 |
| 3 | 워커가 컬럼 추가 | 무시 |
| 4 | 신규 행에 일부 셀만 채움 | 그대로 쓰기, 2행 스타일 복사 |
| 5 | 동일 신규 Alias, 다른 필드 값 | NewRow + 필드별 ConflictCell |
| 6 | 단일 파일 내 중복 Alias | first-wins + 경고 |
| 7 | 빈 Alias 행 | skip + 진단 카운트 |
| 8 | 배포 시 Excel에서 파일 열림 | `PermissionError` 잡아 친절한 메시지, 부분 적용 가능성 명시 |
| 9 | 수식 셀 | `cell.value = ...`로 덮어쓰면 수식 → 리터럴로 교체 (trust user) |
| 10 | `NpcData.merged.xlsx` 기존 존재 | 조용히 덮어쓰기 (파생 산출물) |
| 11 | 셀 32767자 초과 | save 시 raise → try/except로 위치 알리기 |
| 12 | 워커에 Sheet1 없음 | fail fast, 파일 경로 포함 에러 |
| 13 | 팀 폴더가 0개 | 안내 메시지, 사용자가 폴더 만들도록 유도 |

---

## 15. 참고 데이터

- `Sample\NpcData.xlsx`: 마스터 샘플 (Sheet1 ~2636행 × ~200열, A열=Alias, frozen pane 1/1, autofilter)
- `Sample\NpcData.xml`: 스키마 정의 (참고용, 머지 로직에서 사용 안함)
- `Sample\NpcDataTable.json`: JSON 추출본 (참고용, 머지 로직에서 사용 안함)
