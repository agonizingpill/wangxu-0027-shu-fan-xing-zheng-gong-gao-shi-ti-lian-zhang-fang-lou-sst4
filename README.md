# 署范 · 行政公告实体联章防漏

南埠街道档案实训室由 1 名复核员、3 名收发员和 2 名观察员组成。实训人员以前在 `道路通行演练稿.docx` 内填责任科室，在纸面盖章登记簿上写模具号，再由复核员抄成收讫单。相似议题经常缺少联合章，改稿后旧章可能错贴新版，实物模具移交后缺少核对。署范接收演练文稿摘要、业务标签、历次核准流程和实物章印回执，输出可以逐章追溯的演练封套。不存在向真实公众发布的渠道。

## 启动

```bash
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://localhost:18606/health
```

网关 18606、FastAPI 19606、PostgreSQL 18106。API 描述见 `/openapi.json`。五服务围绕 Nginx、FastAPI、后台推断、PostgreSQL 和 Redis 心跳。通过 `/auth/login` 获取 JWT，在后续请求使用 Bearer。域模块在 `backend/domain/`，约束在 `backend/migrations/`。本地运行可安装 `backend/requirements.txt`，设置 `PROJECT_ID`、`DATABASE_URL`、`REDIS_URL` 和 `JWT_SECRET`，分别运行 `uvicorn main:app` 及 `python -m core.queue_worker`。播种以自然键记录 8 份历史章链和 5 枚章模。MIT License。

| 角色 | 演示用户名与密码 | 工作入口 |
|---|---|---|
| 收发员 | `operator / operator-wangxu-demo` | 建卷、编排稿次、触发联章建议，核收本人保管的登记章、运行章 |
| 复核员 | `admin / admin-wangxu-demo` | 维护历史、登记章模，核收本人保管的无障碍章、档案章、经费章，核发演练封套 |
| 观察员 | `viewer / viewer-wangxu-demo` | 查阅稿次、回执、模型近邻及已封封套 |

## 示例流程

1. 09:00 为南埠集市临时通道公告创建 `SW-NOTICE-07`。
2. 09:10 提交第一稿，标记场地和行人，显式指定档案章。
3. 09:15 请求链路推断，查看历史样本和来自书面规则的章。对第一稿实收 `DIE-SW-R`。
4. 10:00 按修正路线追加第二稿，使用第一稿作预期版本。并发编辑持有旧版本号时退回载入当前稿。
5. 10:15 生成第二稿章链，尝试用第一稿回执封套遭拒。
6. 10:30 两个保管人分别录当前版的实物章模和回执。非指定保管人的回执退回。
7. 11:00 主管对最新版所有必收章确认后登记封套 `SW-ENVELOPE-07`。
8. 11:30 观察员查阅胶封清单，并按稿次逐章比对。

稀疏标签用 MultiLabelBinarizer 编码，按 Jaccard 相似度排序，取最多五份正相似历史链路，并以相似度作为各责任章共现权重。登记章和每稿的显式章永远必收，模型补充支持度不低于 0.55 的责任章。少于两个正相似样本不生成建议。快照摘要和近邻留存。标签枚举和章枚举定义在 `terms.py` 及迁移中的数组载体。业务状态以当前稿次、章印和封套是否存在推导。

## 班次留位与实收

复核员以 `/shifts` 开立一个班次，按章科（chapter）给出本班配额。一个章科的留位与实收共用同一额度：`held` 留位和 `received` 实收都占用配额，已实收的章即使改稿也继续扣本班额度。

- `POST /shifts/{id}/proposal` 用章链建议排本班实收。它只看各卷**当前稿次**相对最新章链仍缺的章（已留位或已实收的章不再留位），按久等优先、同批次缺章少者优先的顺序贪心落入各科剩余配额；能在本班收齐的稿整稿优先，收不齐的稿仍尽量补齐有额度的章，没有额度的缺口逐条返回 `chapter_quota_exhausted`。
- `POST /shifts/{id}/reservations` 供收发员同时提交排班。每条请求只领各科**剩余名额**：领到的登记为 `held`，领不到或不合规的登记为 `rejected` 并附缘由（`chapter_quota_exhausted`、`slot_already_held`、`chapter_already_received`、`edition_no_longer_current`、`chapter_not_required`）。不存在的稿次直接 404，不落登记。
- `POST /shifts/{id}/reservations/{rid}/receive` 由留位对应的章模保管人凭留位登记实收，写入 `stamp_impressions` 并把留位置为 `received`；非保管人、已封停或章科不符的章模退回，改稿后未重新留位的旧留位不能再实收。
- 改稿（提交新版次）会先把该卷所有未实收的 `held` 留位转为 `released`，已 `received` 的留位保留并继续占用本班配额；新稿次需重新留位。
- `GET /shifts/{id}` 按状态分组返回各班留位、实收、落空记录及缘由，以及各科剩余额度；`POST /shifts/{id}/close` 封班后不再接受留位与实收。

## 测试

```bash
# 需要一个可达的 PostgreSQL，连接串经 DATABASE_URL 注入；单元测试不依赖数据库
pytest backend/tests
```

`test_shift_planning.py` 覆盖配额贪心的纯逻辑，`test_shifts_integration.py` 与 `test_shift_api.py` 在真实 PostgreSQL 上覆盖留位、实收、改稿释放和角色鉴权的端到端行为。
