# 个人语料风格校准（首次默认） & 微信公众号草稿箱推送（显式按需）

个人语料校准在**首次使用时默认启用**（生成本地节奏锚点），草稿箱推送仍为**严格显式按需扩展**（均纯 Python 标准库实现，零第三方依赖）。

---

## 一、个人历史语料风格校准（首次默认）

没有个人节奏锚点，写出来容易滑向「通用实战派」。首次使用本 Skill 时，默认收集用户过往满意的 **2–3 篇**公众号文章（支持 `.md`、`.txt` 或导出的 `.html`）生成 `style-profile.json`，之后每篇自动传入 `--profile`：

```bash
python scripts/calibrate_style_profile.py \
  --dir "./past-articles" \
  --output style-profile.json \
  --md-output style-profile.md
```

也可指定单篇或多篇文件，并豁免个人真实口头禅或追加专属禁用词：

```bash
python scripts/calibrate_style_profile.py \
  --inputs post1.md post2.md post3.md \
  --allow-words "说白了" \
  --extra-ban-words "家人们,泰裤辣" \
  --output style-profile.json
```

### 校准产物与联动方式

1. **写作前对齐节奏**：阅读脚本输出的 `style-profile.md`（或终端摘要），对齐该作者的**结构偏好**（无小标题叙事派 / 轻量分节实战派 / 高密清单派）、**平均句长与单句成段比例**、以及**高频个人转场词**。
2. **体检时加载个性化阈值**：在阶段三传入 `--profile`：
   ```bash
   python scripts/check_ai_taste.py --input draft.md --profile style-profile.json
   ```
   体检脚本会自动按该作者的历史分位点调整「长难句字数阈值」「最低硬细节密度」「最高加粗密度」以及自定义豁免/禁用词表。

---

## 二、推送至微信公众号草稿箱（仅限用户明确要求时调用）

> **安全铁律**
> 1. **严禁自动推送**：默认交付完本地 HTML 即结束流程；**只有用户明确发出「推送到公众号 / 上传草稿箱」指令时**才允许运行 `publish_wechat_draft.py`。
> 2. **只进草稿箱，绝不群发**：脚本仅调用官方 `/cgi-bin/draft/add`（或更新指定草稿 `/cgi-bin/draft/update`），不包含任何群发或正式发布接口，最终发布必须由用户本人在公众号后台确认。
> 3. **凭证不落代码库**：AppID / AppSecret 只从环境变量或工作区外/已忽略的 `--env-file` 读取，严禁写死在文章、配置或 Git 仓库中。

### 1. 准备工作（首次配置）

1. 登录「微信公众平台 → 设置与开发 → 基本配置」获取 **AppID** 与 **AppSecret**。
2. 将当前机器公网出口 IP 加入公众号后台的 **IP 白名单**（若未添加，接口会返回 `errcode: 40164` 并提示需要放行的具体 IP）。
3. 在终端设置环境变量（或写入本地 `.wechat.env` 并通过 `--env-file .wechat.env` 引用）：
   ```bash
   # Linux / macOS
   export WECHAT_APPID="wx..."
   export WECHAT_SECRET="..."

   # Windows PowerShell
   $env:WECHAT_APPID="wx..."
   $env:WECHAT_SECRET="..."
   ```

### 2. 先跑离线预检（`--dry-run`）

在真正发起网络请求前，可先用 `--dry-run` 检查标题长度（≤64 字）、摘要、待上传的内嵌 base64 图片数（含 `footer-qr.png`）与凭证状态：

```bash
python scripts/publish_wechat_draft.py \
  --markdown draft.md \
  --cover cover.jpg \
  --link-footnotes \
  --dry-run
```

### 3. 正式推送到公众号草稿箱

脚本会自动将正文中的 `data:image/...;base64,...` 内嵌图片（包括文末 `assets/footer-qr.png` 与本地截图）通过 `/cgi-bin/media/uploadimg` 转换为微信官方 `mmbiz.qpic.cn` 图床地址，防止微信后台过滤 base64 图片：

```bash
# 方式 A：直接从 Markdown 渲染并上传封面图推入草稿箱
python scripts/publish_wechat_draft.py \
  --markdown draft.md \
  --cover cover.jpg \
  --author "<作者名>" \
  --link-footnotes

# 方式 B：使用已渲染好的 HTML + 公众号已有永久封面素材 media_id
python scripts/publish_wechat_draft.py \
  --html article-body.html \
  --title "文章标题" \
  --thumb-media-id "<THUMB_MEDIA_ID>"

# 方式 C：覆盖更新草稿箱中已有的某篇草稿
python scripts/publish_wechat_draft.py \
  --markdown draft.md \
  --cover cover.jpg \
  --draft-media-id "<EXISTING_DRAFT_MEDIA_ID>"
```

> 若用户暂时没有准备封面图、只想先把排好版的正文推进草稿箱占坑（稍后去后台手动换封面），在征得用户同意后可加 `--use-footer-as-cover`。
