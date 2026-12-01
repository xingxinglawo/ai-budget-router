# AI 调用预算与模型切换

给团队设定调用额度。每次先按最多可能用量预留预算，收到模型结果后再按实际输出扣费，把不用的余额释放回来。

## 第一次打开

团队调用 AI 前先留预算，按实际用量扣费。 四步样例展示正常扣费、改用便宜模型、故障切换和超额拒绝。最后重放第一笔调用，累计费用仍为 128 个模拟单位。

在仓库目录先运行这条命令。

~~~sh
python demo.py
~~~

[查看完整运行步骤](#运行-api-与测试)

## 这版新增的业务处理

- 团队额度独立。同一团队的预算检查与预留在一个 SQLite 写事务里完成，并发请求不会重复花同一笔余额。
- 先选能力匹配的模型。主模型预算不足或模拟服务不可用时，尝试仍满足能力和预算的候选模型。推理请求只走支持推理的模型。
- 请求编号相同且参数相同，直接返回原结果。同编号换参数返回 409。
- 返回路由尝试、预留额、实扣额和团队台账。全部模拟服务不可用时释放本次额度。

模型是本地模拟，费用是整数演示单位。模拟约定失败尝试不计费。若进程意外退出，未结算的预留会继续占用余额，接入真实计费时需以服务商账单对账后释放。

## 从样例开始

用 Python 3.10+ 运行 `python demo.py`，只使用标准库。四步分别展示普通计费、预算内切换、主模型故障回退、所有报价超预算拒绝。末尾重放第一笔请求，实扣仍为 128。

## 运行 API 与测试

```sh
python -m pip install -r requirements.txt
python test_gateway.py
python -m uvicorn app:app --host 127.0.0.1 --port 8021
```

浏览器打开 http://127.0.0.1:8021/docs。`POST /requests` 提交请求，`GET /teams/support/ledger` 查看余额。临时数据库可通过 `GATEWAY_DB` 指定。本地样例请求如下。

```json
{"team":"support","request_id":"demo-1","input_tokens":10,"max_output_tokens":20,"scenario":"normal"}
```

参考 Cloudflare 近期发布的模型池回退和预算条件。 [Cloudflare AI Gateway 更新](https://developers.cloudflare.com/changelog/product/ai-gateway/)
