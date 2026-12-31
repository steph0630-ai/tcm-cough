import json

from engines import prescription

COLD_TEXT = "咳嗽声重，气急，咽痒，痰白清稀，恶寒无汗，舌苔薄白，脉浮紧"


def _diagnose(client, text=COLD_TEXT, **extra):
    r = client.post("/api/v1/diagnose", json={"text": text, "use_llm": False, **extra})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_prescription_chain_for_top1(client):
    data = _diagnose(client)
    top = data["top"][0]
    assert top["syndrome"] == "风寒袭肺证"
    rx = top["prescription"]
    assert rx["formula"] == "三拗汤合止嗽散"
    assert rx["direction"] == "温"
    assert len(rx["items"]) == 9
    assert rx["has_error"] is False
    assert rx["warnings"] == []
    assert rx["sources"] and rx["disclaimer"]
    assert "麻黄9g" in rx["summary"]
    for it in rx["items"]:
        assert it["dose_min"] <= it["dose"] <= it["dose_max"]
        assert it["nature"] and it["role"] and it["alert"] == ""
        assert it["origin"] == "模板"


def test_modifications_triggered_by_symptoms(client):
    text = COLD_TEXT + "，痰多，胸闷，头痛"
    rx = _diagnose(client, text)["top"][0]["prescription"]
    herbs = {i["herb"]: i for i in rx["items"]}
    assert "瓜蒌" in herbs and herbs["瓜蒌"]["dose"] == 12
    assert "川芎" in herbs and herbs["川芎"]["dose"] == 9
    assert herbs["瓜蒌"]["origin"] == "随证加减"
    applied = {m["add"] for m in rx["modifications_applied"]}
    assert {"瓜蒌 12g", "川芎 9g"} <= applied
    # 未出现的「鼻塞 + 流清涕」不触发辛夷加减
    assert "辛夷" not in herbs


def test_no_modification_without_symptoms(client):
    rx = _diagnose(client)["top"][0]["prescription"]
    assert rx["modifications_applied"] == []
    assert all(i["origin"] == "模板" for i in rx["items"])


def test_pregnancy_flag_warns_cautious_herbs(client):
    data = _diagnose(client, pregnant=True)
    rx = data["top"][0]["prescription"]
    assert data["flags"] == ["pregnant"]
    codes = {w["code"] for w in rx["warnings"]}
    assert "pregnancy" in codes
    ma = next(i for i in rx["items"] if i["herb"] == "麻黄")
    assert ma["alert"] in ("warn", "error")
    assert rx["has_error"] is False  # 慎用只警示，不禁用


def test_eighteen_incompatibilities_and_nineteen_fears():
    assert prescription.check_compatibility(["麻黄", "杏仁", "甘草"]) == []
    hit = prescription.check_compatibility(["甘草", "海藻"])
    assert len(hit) == 1 and hit[0]["type"] == "十八反"
    # 别名归并：天花粉属瓜蒌类、象贝属贝母类，均反乌头
    hit2 = prescription.check_compatibility(["象贝", "制川乌"])
    assert any(h["type"] == "十八反" and "贝母" in h["rule"] for h in hit2)
    hit3 = prescription.check_compatibility(["天花粉", "附子"])
    assert any(h["type"] == "十八反" and "瓜蒌" in h["rule"] for h in hit3)
    hit4 = prescription.check_compatibility(["丁香", "郁金"])
    assert len(hit4) == 1 and hit4[0]["type"] == "十九畏"


def test_dose_upper_limit_and_unknown_herb():
    res = prescription.validate([{"herb": "麻黄", "dose": 30}])
    assert res["has_error"] is True
    assert any(w["code"] == "dose_exceed" for w in res["warnings"])
    assert res["items"][0]["alert"] == "error"

    res2 = prescription.validate([{"herb": "麻黄", "dose": 9}])
    assert res2["has_error"] is False

    res3 = prescription.validate([{"herb": "龙肝", "dose": 9}])
    assert res3["has_error"] is True
    assert any(w["code"] == "unknown_herb" for w in res3["warnings"])


def test_nature_consistency_flags_warm_herb_in_heat_syndrome():
    # 风热证（direction=寒）里塞入大量温性药，应触发药证方向提示
    res = prescription.validate(
        [{"herb": "麻黄", "dose": 9}, {"herb": "陈皮", "dose": 6}, {"herb": "苍术", "dose": 6}],
        direction="寒",
    )
    assert any(w["code"] == "nature_mismatch" for w in res["warnings"])
    assert res["has_error"] is False  # 方向提示为 warn，不阻断流程


def test_adopt_blocks_unsafe_prescription_then_accepts_clean(client, auth):
    r = client.post("/api/v1/preconsult", json={"text": COLD_TEXT, "device_id": "rx-dev"})
    pid = r.json()["data"]["preconsult_id"]
    detail = client.get(f"/api/v1/doctor/preconsult/{pid}", headers=auth).json()["data"]
    top = detail["ai_result"]["top"][0]
    rx = top["prescription"]
    assert rx["formula"] == "三拗汤合止嗽散"

    bad_items = [dict(i) for i in rx["items"]] + [{"herb": "海藻", "dose": 9, "unit": "g", "role": "加减"}]
    bad = client.post(
        f"/api/v1/doctor/preconsult/{pid}/adopt",
        headers=auth,
        json={
            "items": [
                {"field": "syndrome", "action": "adopt", "before": top["syndrome"]},
                {
                    "field": "prescription",
                    "action": "modify",
                    "before": rx["summary"],
                    "after": rx["summary"] + "、海藻9g",
                    "payload": {"formula": rx["formula"], "items": bad_items},
                },
            ]
        },
    )
    assert bad.status_code == 422, bad.text
    assert "配伍禁忌" in bad.json()["message"]
    # 未归档，可重新提交
    assert client.get(f"/api/v1/doctor/preconsult/{pid}", headers=auth).json()["data"]["status"] == "accepted"

    ok_items = [dict(i) for i in rx["items"]]
    ok_items[0] = {**ok_items[0], "dose": 6}
    ok = client.post(
        f"/api/v1/doctor/preconsult/{pid}/adopt",
        headers=auth,
        json={
            "items": [
                {"field": "syndrome", "action": "adopt", "before": top["syndrome"]},
                {
                    "field": "prescription",
                    "action": "modify",
                    "before": rx["summary"],
                    "after": "麻黄6g",
                    "payload": {"formula": rx["formula"], "items": ok_items},
                },
            ]
        },
    )
    assert ok.status_code == 200, ok.text
    emr_id = ok.json()["data"]["emr_id"]
    emr = client.get(f"/api/v1/doctor/emr/{emr_id}", headers=auth).json()["data"]
    assert emr["formula"] == "三拗汤合止嗽散"
    assert "麻黄6g" in emr["herbs_text"]
    saved = json.loads(emr["prescription_json"])
    assert len(saved["items"]) == 9
    assert saved["items"][0]["pharm"] == "麻黄"
