def _create(client, text="咳嗽声重，气急，咽痒，痰白清稀，恶寒无汗，鼻塞流清涕，舌苔薄白，脉浮紧"):
    r = client.post("/api/v1/preconsult", json={"text": text, "device_id": "flow-dev"})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_login_and_auth_required(client):
    assert client.post("/api/v1/doctor/login", json={"name": "zhang", "password": "wrong"}).status_code == 401
    assert client.get("/api/v1/doctor/preconsults").status_code == 401
    assert client.get("/api/v1/doctor/preconsults", headers={"Authorization": "Bearer bad.token.xx"}).status_code == 401


def test_full_loop_submit_fetch_adopt_emr(client, auth):
    created = _create(client)
    pid, code = created["preconsult_id"], created["code"]

    # 待接诊列表可见
    pending = client.get("/api/v1/doctor/preconsults?status=pending", headers=auth).json()["data"]["items"]
    assert any(x["id"] == pid for x in pending)

    # 未调取详情直接提交 -> 409
    r = client.post(
        f"/api/v1/doctor/preconsult/{pid}/adopt",
        headers=auth,
        json={"items": [{"field": "syndrome", "action": "adopt", "before": "风寒袭肺证"}]},
    )
    assert r.status_code == 409

    # 医生站调取 -> 已接诊
    detail = client.get(f"/api/v1/doctor/preconsult/{pid}", headers=auth).json()["data"]
    assert detail["status"] == "accepted"
    top = detail["ai_result"]["top"][0]
    assert top["syndrome"] == "风寒袭肺证"

    # 采纳/修改/驳回
    items = [
        {"field": "syndrome", "action": "adopt", "before": top["syndrome"]},
        {"field": "formula", "action": "modify", "before": top["formula"], "after": "止嗽散"},
        {"field": "treatment", "action": "reject", "before": top["treatment"]},
    ]
    r = client.post(f"/api/v1/doctor/preconsult/{pid}/adopt", headers=auth, json={"items": items})
    body = r.json()
    assert r.status_code == 200, body
    assert body["data"]["status"] == "archived"
    assert body["data"]["adoption_count"] == 3
    emr_id = body["data"]["emr_id"]

    # 状态变为 archived，重复提交被拒
    detail2 = client.get(f"/api/v1/doctor/preconsult/{pid}", headers=auth).json()["data"]
    assert detail2["status"] == "archived"
    assert len(detail2["adoption_logs"]) == 3
    assert client.post(f"/api/v1/doctor/preconsult/{pid}/adopt", headers=auth, json={"items": items}).status_code == 409

    # 病历落库
    emr = client.get(f"/api/v1/doctor/emr/{emr_id}", headers=auth).json()["data"]
    assert emr["final_syndrome"] == "风寒袭肺证"
    assert emr["formula"] == "止嗽散"
    assert emr["treatment"] == ""
    assert emr["preconsult_id"] == pid
    assert "舌" in emr["tongue_pulse"] or "脉" in emr["tongue_pulse"]

    # 医生手动补充病历字段（含「诊断」「处置」）
    r = client.post(
        "/api/v1/doctor/emr",
        headers=auth,
        json={
            "preconsult_id": pid,
            "chief_complaint": "咳嗽3天",
            "present_illness": "受凉后起病",
            "diagnosis": "中医：咳嗽病 · 风寒袭肺证；西医：急性支气管炎",
            "disposal": "检查：\n1. 胸部正位片（DR）\n检验：\n1. 血常规",
        },
    )
    assert r.status_code == 200
    emr2 = client.get(f"/api/v1/doctor/emr/{emr_id}", headers=auth).json()["data"]
    assert emr2["chief_complaint"] == "咳嗽3天"
    assert emr2["formula"] == "止嗽散"
    assert emr2["diagnosis"] == "中医：咳嗽病 · 风寒袭肺证；西医：急性支气管炎"
    assert emr2["disposal"] == "检查：\n1. 胸部正位片（DR）\n检验：\n1. 血常规"

    # 采纳率统计
    stats = client.get("/api/v1/doctor/stats/adoption", headers=auth).json()["data"]
    assert stats["total_suggestions"] >= 3
    assert stats["counts"]["adopt"] >= 1 and stats["counts"]["modify"] >= 1 and stats["counts"]["reject"] >= 1


def test_adopt_validate_fields(client, auth):
    created = _create(client)
    pid = created["preconsult_id"]
    client.get(f"/api/v1/doctor/preconsult/{pid}", headers=auth)
    bad = client.post(
        f"/api/v1/doctor/preconsult/{pid}/adopt",
        headers=auth,
        json={"items": [{"field": "unknown", "action": "adopt", "before": "x"}]},
    )
    assert bad.status_code == 400
    bad2 = client.post(
        f"/api/v1/doctor/preconsult/{pid}/adopt",
        headers=auth,
        json={"items": [{"field": "formula", "action": "modify", "before": "a", "after": "a"}]},
    )
    assert bad2.status_code == 400


def test_asr_and_tongue_placeholder(client):
    r = client.post("/api/v1/asr", files={"file": ("a.wav", b"RIFF0000WAVE", "audio/wav")})
    # 阶段 2 未安装 faster-whisper 时返回 503 明确错误
    assert r.status_code in (200, 503)
    r2 = client.post("/api/v1/tongue", files={"file": ("t.jpg", b"\xff\xd8\xff\xe0", "image/jpeg")})
    assert r2.status_code in (200, 503)


def test_patient_basic_info_and_herbs(client, auth):
    r = client.post(
        "/api/v1/preconsult",
        json={
            "text": "咳嗽声重，气急，咽痒，痰白清稀，恶寒无汗，鼻塞流清涕",
            "device_id": "basic-info-dev",
            "name": "李四",
            "sex": "男",
            "age": 42,
        },
    )
    assert r.status_code == 200, r.text
    pid = r.json()["data"]["preconsult_id"]

    detail = client.get(f"/api/v1/doctor/preconsult/{pid}", headers=auth).json()["data"]
    assert detail["patient_name"] == "李四"
    assert detail["patient_sex"] == "男"
    assert detail["patient_age"] == "42"

    items = client.get("/api/v1/doctor/preconsults", headers=auth).json()["data"]["items"]
    row = next(x for x in items if x["id"] == pid)
    assert row["patient_name"] == "李四" and row["patient_age"] == "42"

    # 药材库列表供医生手工加药（需登录）
    assert client.get("/api/v1/doctor/herbs").status_code == 401
    herbs = client.get("/api/v1/doctor/herbs", headers=auth).json()["data"]["items"]
    assert len(herbs) >= 50
    ephedra = next(h for h in herbs if h["name"] == "麻黄")
    assert ephedra["dose_min"] == 2 and ephedra["dose_max"] == 10


def test_doctor_self_filled_emr_without_ai_quote(client, auth):
    """医生不引用 AI 建议、自行填写证型与处方（修改项 before 为空）也应能归档。"""
    created = _create(client)
    pid = created["preconsult_id"]
    client.get(f"/api/v1/doctor/preconsult/{pid}", headers=auth)
    items = [
        {"field": "syndrome", "action": "modify", "before": "", "after": "风寒袭肺证"},
        {"field": "treatment", "action": "modify", "before": "", "after": "疏风散寒，宣肺止咳"},
        {"field": "formula", "action": "modify", "before": "", "after": "三拗汤合止嗽散"},
        {
            "field": "prescription",
            "action": "modify",
            "before": "",
            "after": "麻黄6g、杏仁9g、甘草6g",
            "payload": {
                "formula": "三拗汤合止嗽散",
                "direction": "温",
                "items": [
                    {"herb": "麻黄", "dose": 6},
                    {"herb": "杏仁", "dose": 9},
                    {"herb": "甘草", "dose": 6},
                ],
            },
        },
    ]
    r = client.post(f"/api/v1/doctor/preconsult/{pid}/adopt", headers=auth, json={"items": items})
    body = r.json()
    assert r.status_code == 200, body
    emr = client.get(f"/api/v1/doctor/emr/{body['data']['emr_id']}", headers=auth).json()["data"]
    assert emr["final_syndrome"] == "风寒袭肺证"
    assert emr["formula"] == "三拗汤合止嗽散"
    assert emr["herbs_text"] == "麻黄6g、杏仁9g、甘草6g"
