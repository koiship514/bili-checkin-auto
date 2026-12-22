# bili-checkin-auto

B 站每日自动签到/投币，基于 [dangks/bilibili_checkin](https://github.com/dangks/bilibili_checkin) 修改，用 GitHub Actions 每天云端自动运行（电脑关机也能跑）。

## 功能

- 观看视频、分享视频、投币（默认每天 1 枚，可在 Secrets 调整 `COIN_ADD_NUM` 0–5）、直播签到、漫画签到
- 投币视频来源支持：动态视频（接口不可用时自动兜底到排行榜/热门）、排行榜、指定收藏夹、指定分区排行榜
- 运行结果可选推送 PushPlus

## 配置（Settings → Secrets and variables → Actions，Repository secrets）

| 名称 | 必需 | 说明 |
|---|---|---|
| `BILIBILI_COOKIE` | 是 | B 站 Cookie，需含 `SESSDATA`、`bili_jct`、`DedeUserID`；多账号用 `###` 分隔 |
| `COIN_ADD_NUM` | 否 | 每天投币数量，0–5（默认 1） |
| `COIN_SELECT_LIKE` | 否 | 投币时是否点赞，1/0（默认 1） |
| `COIN_VIDEO_SOURCE` | 否 | `dynamic` / `ranking` / `fav` / `region`（默认 dynamic） |
| `COIN_FAV_MEDIA_ID` | 否 | 当来源为 `fav` 时使用的收藏夹 media_id |
| `COIN_REGION_RID` | 否 | 当来源为 `region` 时使用的分区 rid（0 全站） |
| `TASK_CONFIG` | 否 | 任务列表，逗号分隔：`share_video,live_sign,manga_sign,add_coin` |
| `PUSH_PLUS_TOKEN` | 否 | PushPlus 推送令牌 |

## 运行

- 每天北京时间约 11:00 自动运行（AFC 0 3 * * *，GitHub 的定时任务可能延迟几分钟到几十分钟）
- 可在 Actions 页面手动触发 `Bilibili Daily Checkin` → Run workflow

## 安全

Cookie 只保存在仓库加密的 Actions Secrets 中，不在代码里。请勿把 Cookie 贴在公开 issue/评论里。
