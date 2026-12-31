def test_orders_requires_auth(client):
    assert client.get("/api/v1/doctor/orders").status_code == 401


def test_order_dictionary_counts(client, auth):
    r = client.get("/api/v1/doctor/orders?limit=200", headers=auth)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["types"] == ["检查", "检验", "西药", "中药"]
    assert data["total"] >= 100 and data["count"] == data["total"]
    counts = {}
    for it in data["items"]:
        counts[it["type"]] = counts.get(it["type"], 0) + 1
    assert all(counts.get(t, 0) >= 10 for t in data["types"]), counts
    # 同名项目全局去重
    names = [it["name"] for it in data["items"]]
    assert len(names) == len(set(names))


def test_order_search_by_name_alias_and_type(client, auth):
    def q(kw, **extra):
        p = {"kw": kw, **extra}
        return client.get("/api/v1/doctor/orders", params=p, headers=auth).json()["data"]["items"]

    # 名称/拼音别名检索：胸片 -> 胸片类检查，排在第一位
    hit = q("胸片")
    assert hit and hit[0]["type"] == "检查" and "胸" in hit[0]["name"]
    # 别名检索：化痰 不带药名也能命中西药祛痰药
    assert any(x["type"] == "西药" and "化痰" in x["kw"] for x in q("化痰"))
    # 类型筛选
    labs = q("血", type="检验")
    assert labs and all(x["type"] == "检验" for x in labs)
    # 多词空格：必须全部命中
    both = q("阿莫西林 克拉")
    assert len(both) == 1 and "克拉维酸" in both[0]["name"]
    # 查不到返回空列表
    assert q("不存在的药xyz") == []


def test_order_type_validation(client, auth):
    r = client.get("/api/v1/doctor/orders", params={"type": "治疗"}, headers=auth)
    assert r.status_code >= 400
