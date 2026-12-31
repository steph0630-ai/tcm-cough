import time

TYPICAL = [
    ("咳嗽声重，气急，咽痒，痰白清稀，鼻塞流清涕，恶寒发热，无汗，头痛，肢体酸楚", "风寒袭肺证"),
    ("咳嗽频剧，气粗，咳声嘶哑，喉燥咽痛，痰黄稠，咯痰不爽，口渴，身热，恶风", "风热犯肺证"),
    ("干咳，连声作呛，喉痒，咽喉干痛，无痰或痰少而黏，唇鼻干燥，口干，微寒，身热", "风燥伤肺证"),
    ("咳声重浊，痰多，因痰而嗽，痰出咳平，痰黏腻成块，胸闷脘痞，呕恶食少，体倦，大便时溏", "痰湿蕴肺证"),
    ("咳嗽气息粗促，喉中有痰声，痰多质黏厚，痰稠黄，咯吐不爽，胸胁胀满，面赤，身热，口干欲饮水", "痰热郁肺证"),
    ("上气咳逆阵作，咳时面赤，咽干口苦，痰滞咽喉难出，胸胁胀痛，症状随情绪波动", "肝火犯肺证"),
    ("干咳，咳声短促，痰少黏白，声音嘶哑，口干咽燥，午后潮热，颧红，盗汗，日渐消瘦，神疲", "肺阴亏耗证"),
]


def test_typical_descriptions_top1(client):
    hits = 0
    for text, expect in TYPICAL:
        t0 = time.perf_counter()
        r = client.post("/api/v1/diagnose", json={"text": text, "use_llm": False})
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert r.status_code == 200
        body = r.json()
        assert body["code"] == 0
        data = body["data"]
        assert data["blocked"] is False
        assert len(data["top"]) == 3
        assert data["top"][0]["syndrome"] == expect, (text, data["top"])
        assert data["top"][0]["evidence"], "必须带证据链"
        assert data["top"][0]["treatment"] and data["top"][0]["formula"]
        assert data["disclaimer"]
        assert elapsed_ms <= 500, f"单次请求超过 500ms: {elapsed_ms:.1f}ms"
        hits += 1
    assert hits >= 6


def test_colloquial_synonyms(client):
    r = client.post("/api/v1/diagnose", json={"text": "怕冷，没汗，咳得厉害，痰白稀", "use_llm": False})
    data = r.json()["data"]
    assert set(data["matched"]) == {"恶寒", "无汗", "咳嗽声重", "痰白清稀"}
    assert data["top"][0]["syndrome"] == "风寒袭肺证"
    assert data["unmatched"] == []


def test_conflict_penalty(client):
    clean = client.post("/api/v1/diagnose", json={"text": "咳嗽声重，气急，咽痒，痰白清稀", "use_llm": False}).json()["data"]
    conflict = client.post(
        "/api/v1/diagnose", json={"text": "咳嗽声重，气急，咽痒，痰白清稀，痰黄稠，恶寒，口渴", "use_llm": False}
    ).json()["data"]
    top = next(x for x in conflict["top"] if x["syndrome"] == "风寒袭肺证")
    assert top["conflict"] is True
    assert top["conflict_pairs"]
    assert conflict["conflicts"]
    # 新增两个互斥症状（痰黄稠 0.6、口渴 0.6）同时触发两对冲突，每对扣 0.15
    assert top["raw_score"] == round((3 * 1.0 + 2 * 0.6) / 10.2, 4)
    assert top["score"] == round(top["raw_score"] - 2 * 0.15, 4)
    assert top["score"] < clean["top"][0]["score"]


def test_risk_gate_blocks_hemoptysis(client):
    r = client.post("/api/v1/preconsult", json={"text": "咳嗽三天，早上咯血", "device_id": "risk-dev-1"})
    data = r.json()["data"]
    assert data["blocked"] is True
    assert data["risk_reason"] == "咯血"
    assert data["code"] is None and data["preconsult_id"] is None
    assert data["advice"]


def test_risk_gate_blocks_high_fever_synonym(client):
    data = client.post("/api/v1/preconsult", json={"text": "发烧不退，一直高烧", "device_id": "risk-dev-2"}).json()["data"]
    assert data["blocked"] is True


def test_blood_streak_is_not_red_flag(client):
    data = client.post(
        "/api/v1/preconsult", json={"text": "干咳，痰中带血丝，口鼻干燥", "device_id": "dev-streak"}
    ).json()["data"]
    assert data["blocked"] is False
    assert data["code"] and len(data["code"]) == 6
    assert data["top"][0]["syndrome"] == "风燥伤肺证"


def test_empty_text_rejected(client):
    r = client.post("/api/v1/diagnose", json={"text": "   "})
    assert r.status_code == 400
    assert r.json()["code"] != 0


def test_preconsult_status_by_code(client):
    created = client.post(
        "/api/v1/preconsult", json={"text": "咳嗽声重，痰白清稀，怕冷，没有汗", "device_id": "dev-1"}
    ).json()["data"]
    assert created["blocked"] is False
    assert created["top"][0]["syndrome"] == "风寒袭肺证"
    assert set(created["matched"]) == {"咳嗽声重", "痰白清稀", "恶寒", "无汗"}
    q = client.get(f"/api/v1/preconsult/{created['code']}").json()["data"]
    assert q["status"] == "pending"
    assert q["preconsult_id"] == created["preconsult_id"]
    assert client.get("/api/v1/preconsult/123").status_code == 400
