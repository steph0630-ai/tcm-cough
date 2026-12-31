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


def test_single_herb_orders_from_herb_library(client, auth):
    """单味中药饮片：与知识图谱共用药材库，可单开一味，带药典用量提示。"""
    def q(kw, **extra):
        p = {"kw": kw, **extra}
        return client.get("/api/v1/doctor/orders", params=p, headers=auth).json()["data"]["items"]

    hit = q("麻黄")
    assert hit and hit[0]["type"] == "中药" and hit[0]["name"] == "麻黄"
    assert hit[0].get("herb") is True
    assert hit[0]["id"] == "herb-麻黄"
    # 字典库自带 detail 为空：用法由医生在弹框里自己选，不自动写入
    assert hit[0]["detail"] == ""
    assert "药典用量 2~10g" in hit[0]["hint"] and "先煎去上沫" in hit[0]["hint"]
    # 药典名/功效也能检索到单味饮片
    assert any(x["name"] == "象贝" and x.get("herb") for x in q("浙贝母"))
    assert any(x["name"] == "紫菀" and x.get("herb") for x in q("止咳平喘药"))
    # 单味饮片只归「中药」类，可按类型筛选
    herbs = q("饮片", type="中药", limit=100)
    assert len(herbs) >= 50 and all(x["type"] == "中药" and x.get("herb") for x in herbs)
    # 饮片名不与中成药/西药重名
    all_items = client.get("/api/v1/doctor/orders?limit=200", headers=auth).json()["data"]["items"]
    names = [x["name"] for x in all_items]
    assert len(names) == len(set(names))
