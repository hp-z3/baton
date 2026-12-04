# Agent 插件化改造计划

状态:已实现并合并到 `master`(本文是当时的设计计划,最终接口以 `engine/plugins/README.md` 为准)。

## 目标

1. 每个 agent(opencode、DSH、WorkBuddy、Antigravity)成为一个自包含的插件目录,引擎和 UI 不再出现任何 agent 名字的硬编码。
2. 启动时让用户勾选启用哪些 agent。**没勾选的 agent 不会被导入,也不会读取它的数据目录。**
3. 本期只做内置的 4 个,随 App 打包。不做云端下载、不做用户自装插件。但加载器按"多个插件根目录"来写,以后加用户目录只需多传一个路径。

不在本期范围:云端索引、签名校验、插件自动更新、第三方插件沙箱。

## 现状:需要拆掉的硬编码

引擎侧:
- `engine/cli.py`:`ADAPTERS` 字典、`_writers()`、`backup` 跳过时的提示里写死了 "DeepSeek Harness"。
- `engine/tests/*`:`READ` / `WRITE` 字典和多处 agent 名字。

UI 侧(`app/Web/app.js`):
- 常量 `AGENTS`、`WRITABLE`、`NAME`、`COLOR`、`ALIAS`、`NO_NATIVE`。
- 图标按 `img/<agent>.png` 拼路径。
- 按 agent 名字分支的行为:
  - Antigravity:转交前必须退出的提示,共 5 处(转交面板、日志、命令面板、右键菜单、拖拽停靠栏)。
  - opencode:完成页的 `opencode -s <id>` 复制命令。
  - Antigravity:完成页的"重新打开后在列表里找"提示。
  - DSH:备份步骤"无需备份"的文案,以及完成页"只新建会话目录"的文案。
- `state.target` 默认值写死为 `opencode`。
- 快捷键 ⌘2–⌘5 按 `AGENTS` 下标取值。

## 插件格式(接口版本 `api: 1`)

```
engine/plugins/<id>/
  plugin.json     # 清单
  adapter.py      # 必须:available() / list_sessions(limit) / load(session_id)
  writer.py       # 可选:write() / delete(),可选 backup()、NATIVE
  icon.png        # 图标
```

`plugin.json` 字段:

| 字段 | 含义 |
|---|---|
| `api` | 接口版本,引擎只加载自己支持的版本 |
| `id` | 与目录名一致,同时是会话 `source` 字段的值,不能改(历史记录、归档标记都用它) |
| `name` | 显示名 |
| `color` | 拖拽停靠栏等处用的主题色 |
| `aliases` | ⌘K 命令面板的搜索别名(现在的 `ALIAS`) |
| `writable` | 是否有 writer |
| `native` | 是否支持原生写入(现在的 `NATIVE` 和 `NO_NATIVE`) |
| `backup` | `"db"` 或 `"none"`,用于进度条文案 |
| `quit_required` | 可选,`{app, hint}`:写入前必须退出的应用,UI 统一渲染警告 |
| `resume_command` | 可选,如 `opencode -s {id}`,完成页显示"复制命令" |
| `open_hint` | 可选,完成页"在哪里打开新会话"的说明 |

`native` 以 `plugin.json` 为准,`writer.NATIVE` 只作为兜底,避免两处不一致。

## 引擎设计

新增 `engine/registry.py`:
- `discover(roots)`:扫描插件根目录,校验清单(必填字段、`api` 版本、`id` 与目录名一致),坏插件记录错误并跳过,不拖垮其他插件。
- `load(id)`:惰性 `importlib.import_module`,只在插件被启用且被用到时才导入。
- 启用状态存在 `meta.db` 新表 `plugin(id text primary key, enabled int)`。表里没有任何行代表"从未选择过",即首次运行。

CLI 变化:
- `list` / `show` / `handoff` 改为通过 registry 取 adapter / writer,只处理已启用的插件。
- 新命令 `plugins`:返回每个插件的清单、`available`(本机是否装了该 agent)、`enabled`、图标(base64 data URI,CSP 已允许 `data:`)、以及 `first_run` 标记。
- 新命令 `plugins set <id> 0|1`:只写自己的 `meta.db`,不碰任何 agent 数据。
- 以上命令加入 Swift `EngineRunner.allowed` 和 `tools/dev_server.py` 的 `READ_CMDS`。

文件迁移用 `git mv`,保留历史:
- `engine/adapters/<id>.py` → `engine/plugins/<id>/adapter.py`
- `engine/writers/<id>_writer.py` → `engine/plugins/<id>/writer.py`
- `engine/writers/_backup.py` → `engine/backup.py`
- `app/Web/img/<id>.png` → `engine/plugins/<id>/icon.png`
- 相对导入从 `..uir` 改为 `...uir`。
- writer 备份函数统一叫 `backup()`(WorkBuddy 现在叫 `backup_db`,`cli.py` 里的 `getattr` 回退逻辑随之去掉)。

## UI 设计

- 启动时调用 `plugins`,把 `AGENTS`、`NAME`、`COLOR`、`ALIAS`、`WRITABLE`、`NO_NATIVE` 改成由结果派生的变量。图标改用返回的 data URI。
- 上面列出的 agent 名字分支全部改为读清单字段(`quit_required`、`resume_command`、`open_hint`、`backup`)。
- `S.target` 默认取第一个可写且不是来源的插件。
- 首次运行显示"选择要接入的 Agent"面板:每个插件一行(图标、名称、是否检测到),检测到的默认勾选,未检测到的置灰且不可勾选,至少选一个才能继续。
- 之后在 ⌘K 命令面板和侧栏加"管理 Agent"入口,打开同一个面板。
- 取消勾选后,该 agent 的会话从列表里消失,但转交历史和归档标记保留(现有代码已用 `NAME[a] || a` 兜底)。

## 分步计划

每步一个提交,每步结束时 App 都能正常运行。

1. **基线**:在改动前用 `list`、`show` 导出各 agent 的 JSON 到 `/tmp/baton-baseline/`(只读命令,安全),后面用来对比。
2. **搬家**:建 `engine/plugins/<id>/`,`git mv` 文件,写 4 份 `plugin.json`,写 `registry.py`,`cli.py` 改走 registry(此时全部默认启用)。验收:`list` 输出和基线逐字节一致。
3. **启用状态**:加 `plugin` 表、`plugins` 和 `plugins set` 命令,`list` 只返回已启用插件。Swift 白名单和 dev server 同步加命令。
4. **UI 数据驱动**:`app.js` 去掉全部硬编码,改读 `plugins` 结果。验收:界面和改动前一致。
5. **选择面板**:首次运行面板、管理入口、空状态(一个都没选时的提示)。
6. **测试和文档**:
   - 新增 `test_registry.py`,用临时目录里的假插件测清单校验、坏插件跳过、启用状态,不依赖真实 agent 数据。
   - 更新 `test_handoff.py` 和 `test_readers.py` 的导入方式。
   - 更新 `CLAUDE.md`(架构、"新增 agent"一节)和 `README.md`。
   - 新增 `engine/plugins/README.md`,写明接口约定,方便以后加插件。
7. **验证**:跑 `test_readers`(只读);`./build_app.sh` 后用 `BATON_SNAPSHOT` 做界面自检;用 Playwright 连 `tools/dev_server.py` 走一遍首次运行面板。真实写入的 `test_handoff` 和 `BATON_PROBE` 会往你本机的 agent 数据里建会话,执行前会先问你。

## 风险

- **升级用户**:已有数据但 `plugin` 表为空。会被当成首次运行,弹出一次选择面板。见下面的待定问题 1。
- **`source` 值不能变**:`meta.db` 的归档表和转交记录都按 `source`(即插件 id)存,清单里的 `id` 必须保持 `opencode`、`dsh`、`workbuddy`、`antigravity`。
- **打包**:`build_app.sh` 的 rsync 会带上 `engine/plugins/` 下的 json 和 png,不需要改;但 `app/Web/img/` 里不再有 4 个 agent 图标,要确认 `icon.png`(应用自身图标)不受影响。
- **Antigravity 写入逻辑和 protobuf 解码**原样搬走,不改一行,避免引入回归。

## 待定问题

1. 已有用户升级后:弹一次选择面板(默认勾选所有检测到的),还是静默启用所有检测到的、只在"管理 Agent"里能改?建议前者。毕竟这是这个功能的主入口。
2. 未检测到的 agent 在面板里是置灰显示,还是直接隐藏?建议置灰,这样用户知道它被支持。
3. 图标放进插件目录(推荐,插件自包含),还是继续放 `app/Web/img/`?
