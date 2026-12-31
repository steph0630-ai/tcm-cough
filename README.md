# 中医咳嗽智能诊疗系统（tcm-cough）

按《中医咳嗽智能诊疗系统 · 技术方案》实现：`症状文本 → 证候要素 → 7 类证型排序 → 治法方药`。
图谱推理为主，LLM 仅做归一化兜底；两端共用 FastAPI 后端。

## 当前进度

| 阶段 | 状态 | 说明 |
|---|---|---|
| 阶段 0 知识图谱与辨证内核 | ✅ 完成 | 7 证型 / 88 症状 / 3 对互斥 / 红旗闸门；7 条典型描述 Top-1 命中 7/7，单次请求 < 2 ms |
| 治法方药与用药安全 | ✅ 完成 | `herbs.json`（52 味药性味/药典用量/妊娠提示）+ `formulas.json`（7 方组成 + 21 条随证加减）+ 十八反十九畏硬拦截；采纳前二次校验，配伍禁忌/剂量越界/妊娠禁用返回 422 |
| 阶段 1 双端闭环 | ✅ 后端 + 医生站完成；安卓源码完成待真机编译 | 单号状态机、采纳日志、病历、门诊医生站工作台（接诊列表 / 电子病历文书 / 悬浮圆球查看并引用手机端结果）；安卓工程缺 Gradle/SDK 未在本机构建 |
| 阶段 2 多模态 | 🚧 接口与纠错已预留 | `/asr` `/tongue` 入口就绪；faster-whisper、舌象模型待安装/训练 |
| 阶段 3 实验与论文 | ⏳ 未开始 | 采纳率统计接口 `/doctor/stats/adoption` 已可用 |

## 目录

```
tcm-cough/
├── server/          FastAPI 后端（阶段 0+1 全部接口）
│   ├── api/         patient.py / doctor.py
│   ├── services/    diagnose / preconsult / emr / multimodal
│   ├── engines/     kg / normalizer / scorer / risk / prescription / tongue
│   ├── llm/         client.py（统一封装 + 超时重试 + 全量日志）
│   ├── db/models.py SQLite 5 表 + JWT + 密码哈希
│   ├── data/        kg.json / synonyms.json / herbs.json（药材库）/ formulas.json（方药模板）
│   └── tests/       pytest 22 项
├── web/             医生站 Vue3 + Vite + Element Plus（门诊医生站工作台：接诊列表 / 电子病历文书 / 手机端结果引用弹窗）
└── app/             安卓患者端 Kotlin + Compose + Retrofit + ViewModel/StateFlow
```

## 启动

### 1. 后端（端口 8000）

```bash
cd server
pip install -r requirements.txt
# 可选：复制 .env.example 为 .env 并设置 TCM_LLM_API_KEY（不设置则纯词典归一化）
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

- 首次启动自动建表并写入医生账号 `zhang / tcm123456`（可用 `TCM_DOCTOR_USERNAME` / `TCM_DOCTOR_PASSWORD` 覆盖）。
- 测试：`python -m pytest tests -q`（22 passed）。
- curl 自测：

```bash
curl -X POST http://127.0.0.1:8000/api/v1/diagnose \
  -H "Content-Type: application/json" \
  -d '{"text":"咳嗽声重，痰白清稀，怕冷，没有汗，舌苔薄白，脉浮紧","use_llm":false}'
```

### 2. 医生站（端口 5173，代理 `/api` → 8000）

```bash
cd web
npm install
npm run dev      # 打开 http://localhost:5173
```

流程：登录 → 门诊接诊（待接诊列表，或输入 6 位单号调取）→ 双击进入医生工作台 → 顶部仅展示患者基本信息（姓名 / 性别 / 年龄 / 单号 / 状态），**电子病历、诊断、药方默认全部为空**（字段名保留），由医生自行填写；右下角有一个悬浮圆球，点击后弹出患者在安卓手机端得到的结果——**患者提供的症状、安卓端诊断结果（Top-3 证型、治法、方剂、证据链）、安卓端建议药方**（药味/剂量/功效/加减/警示）。

弹窗内支持**逐项勾选**：症状区的每个标准症状前、药方表的每味药前都有复选框（标题处的全选框支持全选/半选/全不选，默认全选），只引用勾中的项。底部有「引用所选（n/3）」与「全部引用」两个按钮：引用「症状」时，所选普通症状填入主诉、现病史，所选舌脉类症状填入舌象脉象；引用「诊断」填入中医辨证、治法、方剂；引用「方药」只把勾选的药味（含剂量）填入饮片处方（可在病历里继续改剂量、删药或加药）。在弹窗中点击 Top-2/Top-3 卡片可切换要引用的证型（药味勾选随之切换为该证型的全选）。医生也可以完全不引用，直接手填病历：饮片处方区提供药味下拉搜索（含性味与药典常用量，选中药名自动带常用剂量）。

点「提交归档」后自动生成门诊病历（处方落库前后端再跑一次配伍禁忌 / 妊娠 / 剂量 / 药证校验，`has_error` 返回 422）；历史病历可继续修订并保存。

左侧菜单仅保留三项：**门诊接诊 / 医生工作台 / 历史病历**（按需求删去采纳率、修改率、驳回率等统计看板）。归档时文书字段与手机端首选建议一致记「采纳」、不同记「修改」、留空记「驳回」，仍写入 `adoption_log` 供论文使用，只是不在页面上显示统计。

![门诊医生站工作台（进入时电子病历为空）](docs/screenshots/workbench.png)

![点击圆球弹出的手机端预问诊结果](docs/screenshots/quote-dialog.png)

### 3. 安卓患者端

用 Android Studio 打开 `tcm-cough/app` 目录（Gradle 8.7+ / JDK 17 / compileSdk 34）。
模拟器通过 `http://10.0.2.2:8000/api/v1/` 访问本机后端，已配置 `networkSecurityConfig` 允许明文 HTTP。
真机调试需把 `data/ApiClient.kt` 的 `BASE_URL` 改为电脑局域网 IP 并在 `res/xml/network_security_config.xml` 中加该域名。

## 接口清单

| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| POST | `/api/v1/diagnose` | 否 | 直接辨证 + 治法方药建议（`pregnant: true` 触发妊娠用药校验） |
| POST | `/api/v1/preconsult` | 否 | 提交症状（可选 `name`/`sex`/`age` 患者基本信息）→ 单号 + Top-3 + 方药建议；命中红旗只回转诊提示、不落库 |
| GET | `/api/v1/preconsult/{code}` | 否 | 6 位单号查状态 |
| POST | `/api/v1/asr` | 否 | 语音转写 + 术语纠错（依赖 faster-whisper，未装返回 503） |
| POST | `/api/v1/tongue` | 否 | 舌象识别（阶段 2 选做，占位返回 503） |
| POST | `/api/v1/doctor/login` | 否 | 返回 JWT |
| GET | `/api/v1/doctor/preconsults?status=` | 是 | 列表（pending/accepted/archived），含患者姓名/性别/年龄 |
| GET | `/api/v1/doctor/preconsult/{id}` | 是 | 详情 + AI 结论；`pending→accepted` |
| POST | `/api/v1/doctor/preconsult/{id}/adopt` | 是 | 采纳/修改/驳回；写 `adoption_log`、置 `archived`、生成 `emr_record`，同一事务；`prescription` 字段带 `payload` 时先过安全校验 |
| POST | `/api/v1/doctor/emr` | 是 | 新建/补充病历字段 |
| GET | `/api/v1/doctor/emr/{id}` | 是 | 查看病历 |
| GET | `/api/v1/doctor/herbs` | 是 | 药材库（52 味，性味、归经、药典常用量、功效），供医生手填处方时下拉选药 |
| GET | `/api/v1/doctor/stats/adoption` | 是 | 采纳率/修改率/驳回率（论文指标；**医生站页面已不展示**，仅接口保留） |

统一响应 `{code, message, data}`，`code=0` 成功；错误码：`1` 业务参数错误、`401` 登录失效、`404` 不存在、`409` 状态机冲突、`422` 用药安全校验未通过、`1001` 参数校验、`500` 服务端错误。

## 关键实现约定

1. **打分**：`score = Σ命中权重 / Σ证型全部症状权重`，主症 1.0 / 次症 0.6 / 舌脉 0.8；冲突对每命中一对扣 `conflict_penalty=0.15`（`kg.json` 可调），下限 0，并标记 `conflict`。权重来源为教材主次关系（待论文回填出处）。
2. **归一化**：最长匹配扫描（标准名 + kg.json 内 synonyms + synonyms.json 全局口语表），未覆盖片段才调用 LLM，LLM 输出必须命中 `kg.json` 标准症状名否则丢弃。未配置 Key 时自动跳过，`unmatched` 原样返回。
3. **红旗闸门**：`engines/risk.py` 硬规则，含口语别名（咳血/高烧/喘不过气等），在 `/preconsult` 中先于辨证执行，命中则不生成预问诊单。
4. **方案内一处冲突的处理**：文档红旗列表含「痰中带血」，但「痰中带血丝」是风燥伤肺、肺阴亏耗的次症，直接子串匹配会把这两类证型全部拦掉。实现上用 `PROTECTED_PHRASES` 遮蔽「痰中带血丝」，仅大咯血/痰中带血（不带"丝"）才拦截。**此项需在论文/答辩前确认口径**。
5. **数据模型**：`preconsultation.id` 采用 `YYYYMMDD+3位序号` 字符串（对齐方案示例 `20261231001`），`code` 为 6 位数字随机唯一单号；其余表字段与方案一致。医生登录账号使用 `doctor.name`。
6. **安全**：密码 PBKDF2-SHA256（12 万轮），JWT 为自实现 HS256（agent 无额外依赖），所有 SQL 参数绑定；API Key 仅存在于服务端环境变量；`CORS` 当前放开便于演示，上线需收敛。
7. **LLM 日志**：每次调用写入 `server/logs/llm.jsonl`（模型、耗时、重试、响应），用于论文统计。
8. **治法方药（证—法—方—药）**：`engines/prescription.py` 把证型映射到代表方与逐药剂量（`formulas.json` 模板 + `herbs.json` 药性/用量/妊娠提示），再按命中症状触发随证加减，最后跑四类校验：十八反十九畏（硬拦）、妊娠慎用/禁用（`pregnant` 标记）、药典用量上下限、药证寒热方向一致（温性药占比 > 40% 提示）。全部为规则计算，**药味与剂量不经过 LLM**；医生在工作台可在病历中直接改剂量、删药、或从药材库下拉搜索添加药味，提交归档时后端再校验一次，`has_error` 则 422 拒绝落库。

## 待办（按方案尚未完成的部分）

- [ ] 安卓工程在 Android Studio 首次编译（本机无 Gradle/SDK，未验证编译）
- [ ] 阶段 2：安装 `faster-whisper`，安装 `pypinyin` 提升术语纠错；舌象数据集验证与模型训练、接入 `engines/tongue.py`
- [ ] 阶段 3：MTCMB 200 例 + 自建口语化测试集，四组对比与消融脚本（可直接复用 `/api/v1/diagnose`）
- [ ] 权重出处与各阶段阈值回填；舌象数据集可获取性确认
- [x] 配伍禁忌（十八反十九畏）、妊娠用药、药典用量上限与药证一致性校验（已接入 `/diagnose`、审核页与采纳闸门）
- [ ] 方药加减规则目前按标准症状名 AND 触发，可继续补教材加减条目与中成药通用名；剂量刻意只标「参考」不给处方
