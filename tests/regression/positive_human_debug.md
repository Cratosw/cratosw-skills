---
title: 把公众号草稿箱推送脚本调通，我踩了三个微信接口的暗坑
theme: tech-blue
---

> 周末给自己的内容脚本补了一个自动推草稿箱的功能，本来以为调三个 REST 接口半小时就能下班，结果被微信后台的 IP 白名单和图片编码折腾了两个多小时。记一下真实踩坑过程，省得后面自己再忘。

## 报错 40164：刚写完发请求就被门卫拦了

脚本第一版写得很快，拿 `urllib.request` 拼好 AppID 和 AppSecret，本地一跑，直接甩回来一行 JSON：`errcode: 40164, invalid ip`。

我愣了一下。以前以为拿了 Secret 就能调，结果微信公众平台对 `token` 接口强制查出口 IP。

更麻烦的是我当时开着代理，本机查出来的公网 IP 和请求实际出去的 IP 压根不是同一个。来回改了 3 次白名单都没过，最后干脆直接从 `errcode: 40164` 报错里把微信识别到的那个 IP 抠出来填进后台，才算拿到 `access_token`。这段前后花了我 25 分钟。

## 图片发上去全是裂图，微信根本不吃 base64

拿到 token 以后，我直接把渲染好的 `article-body.html` 塞进 `/cgi-bin/draft/add`。接口返回 200，草稿箱里也确实多了一篇。

点开预览一看，文末二维码和两张本地截图全裂了。

查了下返回体里的 `content` 字段，微信服务端直接把 `data:image/png;base64,...` 的 `src` 给剥掉了。没办法，只能在推草稿之前加一道预处理：正则把正文里的本地图和 base64 全抽出来，挨个上传到 `/cgi-bin/media/uploadimg`，拿到 `mmbiz.qpic.cn` 的链接再替换回 HTML。

改完再跑了一遍，这次 4 张图全部正常显示，整篇推上去耗时 4 秒。

## 封面图必须是永久素材，不能复用来路不明的链接

本来想偷懒，把刚才 `uploadimg` 返回的 URL 直接填进 `thumb_media_id`，结果立刻报 `errcode: 40007`。

翻了接口说明才发现，封面图只认 `/cgi-bin/material/add_material?type=image` 返回的永久 `media_id`，而且大小卡在 10MB 以内。

后来我加了个 `--dry-run` 预检参数，推之前先把标题字数、待上传图片数和凭证全打出来看一眼，确认没错再真发请求。跑了 6 次实测下来，从改完 Markdown 到躺进公众号草稿箱，耗时从以前手动复制调格式的 15 分钟缩到了 10 秒。

```bash
python scripts/publish_wechat_draft.py --markdown draft.md --cover cover.jpg --dry-run
```

> 💡 记个教训：以后调第三方老接口，先跑通最小请求看真实报错，比埋头看半天文档管用得多。
