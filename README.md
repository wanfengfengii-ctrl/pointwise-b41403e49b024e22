# 清河影像展双屏对照服务

策展员把摄影小组的原图与屏幕尺寸整理成固定稿版，场务为双屏排页并逐屏派发，设备在实际出画后确认。志愿者按取证号申请一份现场对照件，带班员闭场后按号领取旧件、原图和目录。示例使用合成 PNG。

## 运行

使用 Python 3.11 标准库。平台物化后提供 `check_project.py`。

```sh
python3 -B check_project.py
python3 -B -m examples.demo
```

手动启动时，在项目目录的三个终端分别运行以下命令。展务和签发共用展务库，设备状态保存在单独的屏端库。初次启动建表，重复启动保留用户数据。所有监听均绑定在 `127.0.0.1`。

```sh
python3 -B -m app.program.http control --db exhibition.sqlite --display-db screens.sqlite --port 8100
python3 -B -m app.program.http observer --display-db screens.sqlite --port 8101
python3 -B -m app.program.http signer --db exhibition.sqlite --source http://127.0.0.1:8101 --port 8102
```

`examples/demo.py` 给出完整请求链及可复用的 HTTP 请求示例。POST 使用 JSON 对象，GET 使用查询参数。编号是非空字符串，稿版和排页项编号是正整数。查询键各传一次。

## 策展和排页

| 展务操作 | 输入和结果 |
| --- | --- |
| `POST /artwork` | `artwork`、`size: [宽,高]` 和标准 Base64 `data`。重复登记同一原件可核回原值，异内容冲突。 |
| `GET /artwork?artwork=p` | 按图件号读登记尺寸和原字节。 |
| `POST /draft` | `draft` 与 `pages`，每页含 `picture`、`artwork`、`screens`。例如 `screens: {"A": [1920,1080]}`。允许保留待补齐的图件引用。 |
| `GET /draft?draft=left`、`GET /proof?draft=left` | 读取当前草稿或逐页校样。校样报告列出问题和可计算的屏适配矩形。 |
| `POST /publish`、`GET /revision?revision=1` | 以 `draft` 发行完整稿版，或读取固定稿版。发行拒绝时 `revision` 为 null，报告附问题。 |
| `POST /session`、`GET /session?session=summer` | 以 `session` 和两个 `screens` 登记展次。每个屏对象含 `screen` 和 `size`。 |
| `POST /plan`、`GET /plan?session=summer` | POST 含 `session`、`queues`。队列按屏号键控，各项含 `revision`、`picture`。返回固定出处与 `item`、`position`、`viewport`。 |
| `POST /open` | 传 `session`，在两屏排页就绪后开场。 |

稿版指定画面可用的屏号及尺寸。排页要求登记尺寸匹配稿版，并按原图像素等比居中计算。限制边贴合屏幕，另一边同比例向下取整且至少一像素，左上取整后的余量给右下。P 的 1200×800 原图在 1920×1080 的 A 屏上得到 `(150, 0, 1620, 1080)`。R 的 900×1200 原图在 1080×1920 的 B 屏上得到 `(0, 240, 1080, 1440)`。两屏全数解析成功才替换排页，原动作保存其固定目标。

## 出画、取证和领取

| 操作 | 输入和结果 |
| --- | --- |
| 展务 `POST /turn`、`GET /turn? action=...` | POST 传 `session`、`screen`、`item`、`action`，登记切页。同号同参核回该动作。GET 查询键为 `action`。 |
| 展务 `POST /dispatch` | 传 `action`，将已登记动作放入设备可领取状态。 |
| 展务 `POST /present`、`GET /receipt?screen=A&action=...` | POST 传 `screen` 和 `action`。设备在实际出画时确认，返回含 `presentation` 的原动作回执。同号再次提交返回原执。GET 核回指定历史动作。 |
| 展务 `POST /device/reopen`、`POST /device/readability` | 传 `screen`，后者另传布尔 `readable`。重开后等待一次新的出画确认。暂不可读期间可以确认出画。 |
| 展务或观察 `GET /observe?screen=A` | `sample` 载明当前实际出画的展次、屏、稿版、画面、图件、矩形和任次。无当前可读样本时为 null。另附 `current_action`（设备当前已确认的动作，暂不可读时保留、重开清空）与 `confirmed`（该屏曾确认过的动作，按出画顺序）。 |
| 签发 `POST /capture`、`GET /capture/status?capture=C1` | POST 传 `capture`、`left`、`right`，两屏有序且不同。`state` 为 `pending` 或 `issued`。待核时 `artifact` 为 null，已签 POST 返回原签件对象，GET 状态中的 `artifact` 为签件号。 |
| 签发 `POST /live-capture` | 传 `capture`、`session`、`left_action`、`right_action`，指认签件当刻仍在两屏上的出画任次。已签返 200、待核返 202，字段和资格见 `LIVE_CAPTURE.md`。 |
| 展务 `POST /close` | 传 `session`。返回固定闭场号和该展次截至交割时的有序签件号。闭场后的展次拒绝新的切页和签件，已派发动作的原确认仍可核回或办理。 |
| 签发 `GET /retrieve?number=...` | 签件号返回固定签件和两侧原图，闭场号返回固定清单。 |

签件依赖本轮在同一展次取得的实际共显证据。派发之后、实际确认之前，观察仍报告原画。屏内任次按实际新确认顺序增长。重开保留历史任次，跨两屏的取证无需比较设备时钟。待核可以原号同参重办，复投已签取证号直接返回原件。相同取证号换屏或交换左右顺序均冲突。业务状态冲突返回 409，未知记录返回 404，输入或业务校验失败返回 422，缺少请求字段和无效 JSON 请求返回 400。
