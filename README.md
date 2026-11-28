# 社区多语讲堂字幕值班台

值班台为社区中心讲堂排练提供双语字幕服务。校对员把讲者的中文原稿和志愿译员的西语稿按讲解拍发行。场务装载两块模拟屏，播放员逐拍送显和人工撤屏。管理员讲后可查按屏实际提交顺序固定的字幕、停显与稿源。

## 运行

仅需 Python 3.11 标准库。从项目根目录运行。回归入口 `check_project.py` 由交付平台提供，执行 `tests` 包的完整 `unittest` 回归。

```sh
python3 -B check_project.py
python3 -B demo.py
python3 -B -m show.http --data-dir var --port 8765
```

服务绑定 `127.0.0.1`。数据目录含 `stage.sqlite3`、`left.sqlite3` 和 `right.sqlite3`。重开相同目录会保留已发布稿件、装载、现画面、原执、实收和固定复盘。每块模拟屏按场保存自己的装载与画面。演示在新的临时目录运行，使用 `samples/day.json`，结束时清理该目录。HTTP 回归同样使用独立测试目录及临时端口。

## 当天值班

1. 校对员导入中西语稿，每段含语言、原段号、文本和整数拍窗。
2. 系统分别排序两语卡，检查窗口后冻结一份发行。样例中文 Z1 覆盖 [1,3)，Z2 覆盖 [3,5)，西语 E1 覆盖 [1,2)，E2 覆盖 [3,5)。
3. 场务给左屏装中文、右屏装西语，两块屏各自确认发行和卡表。
4. 播放员从第 1 拍顺推。第 2 拍左屏保持 Z1，右屏明确显示为空。第 3 拍对应 Z2 和 E2。
5. 演练第 3 拍右屏已出画但回包丢失。场务保留待核单号，播放员可凭号查本屏原执。
6. 播放员撤下右屏。停显留下独立原执，左屏保留 Z2。
7. 首次散场发现右屏第 3 拍待核。播放员凭原号向场务补交该屏原执。
8. 再办散场。复盘按屏端先出 E2 再停显的顺序保存，即使场务先收到停显。
9. 管理员重开原库，按件号查固定复盘和原发行出处。

半开窗口采用 `start <= beat < end`，相接处只取后卡。两语同拍覆盖合法，同语交叠整批退回。端点为整数，布尔值除外，且起拍须小于末拍。有效文本原样保存，全空白文本退回。无卡拍的 `frame` 为 `{"text":null,"source":null}`。实际序号在每块屏的该场内从 1 递增，以首次实际受理顺序计。首次迟到的派单按其实际受理顺序留下原执，同号复领保留当下画面。固定派单的所有权和稿源始终保持原值。

## JSON HTTP

`show`、`request_id` 等路径标识由英文数字开头，可使用英文数字、点、下划线和连字符，至多 128 字符。反馈错误格式为 `{"error":"错误码", ...}`。无效 JSON 返回 400，字段或类型错误返回 422。以下请求体均为 JSON 对象。

| 方法与路径 | 请求和结果 |
| --- | --- |
| `POST /releases` | 提交 `segments` 列表，每项含 `language`、`segment_id`、`text`、`start`、`end`。语言为 `zh` 或 `es`，两语须各有稿。返回 201、`release_id` 和逐语 `cards`。 |
| `POST /shows/{show}/load` | 提交 `request_id`、`release_id`、`screens`，如 `{"left":"zh","right":"es"}`。返回逐屏确认及 `ready`。同场按原发行及配置复投可补装。未知发行 404，场次绑定冲突 409。 |
| `POST /shows/{show}/advance` | 提交 `request_id` 和 `beat`。返回逐屏固定派单、收执或待核。未就绪、跳拍、异参复投、已封场的新拍返回 409。试点另传 `languages`，逐屏列出本拍选中的语言；画面被本屏保显义务阻挡时该屏返回 `status: "blocked"` 和 `blocking_languages`。 |
| `POST /shows/{show}/protection` | 试点开场提交 `owners`，如 `{"zh":"right","es":"left"}`，返回场号与分工。两屏装妥无在途派单且初始屏实显该语言时可启用；同配置复领，改配置 409。 |
| `POST /shows/{show}/handoffs` | 提交 `request_id`、`language`、`from_screen`、`to_screen` 办理逐语言接替，返回 `status`（`pending`、`done`、`rejected`）及办成时的 `receipt`。同语一次一笔。 |
| `GET /shows/{show}/handoffs/{request_id}` | 查已登记接替状态，未知号 404；查询不送显、不承接或解除。 |
| `POST /screens/{screen}/blank` | 提交 `show` 和 `request_id`。返本屏停显原执，同号同参可复领；场屏不符或原号异参返回 409。被本地保显义务阻挡时返回 409 和 `blocking_languages`。 |
| `GET /screens/{screen}/receipts/{request_id}` | 从本屏库读取原实显或停显原执。找不到返回 404。 |
| `GET /screens/{screen}/state?show={show}` | 读取本屏该场已装卡表、现画面和当前实际序号。未装载返回 404。 |
| `POST /shows/{show}/reports` | 提交 `screen` 和本屏 `request_id`，由场务查回屏端原执并核收。找不到原执返回 404，归属或内容不符返回 409。 |
| `GET /shows/{show}/progress` | 查询逐屏装载确认、待核派单、实显和停显实收。未知场返回 404。 |
| `POST /shows/{show}/close` | 提交 `request_id`。欠件时返回 409 和 `pending` 派单号；证据齐备返回 `review_id`。同场重办返回原件号。 |
| `GET /reviews/{review_id}` | 读取固定复盘件，包括每屏截面序号和按实际顺序排列的记录。未知件号返回 404。 |

派单中的 `order_id` 是屏端查执时使用的 `request_id`。停,显原执和派单空画面的 `kind` 分别为 `blank` 和 `display`。核收逐项核对场、屏、发行、语言、派单、拍及实际画面。进度查询不发单或补核。散场读取各屏当时已提交的独立截面，纳入截面内可核实的人工停显。截面之后的停显仍可查原执，固定复盘保持原内容。
