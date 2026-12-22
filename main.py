import os
import sys
import time
from datetime import datetime, timedelta, timezone
from loguru import logger
from bilibili import BilibiliTask
from push import format_push_message, send_to_pushplus

class BeijingFormatter:
    @staticmethod
    def format(record):
        dt = datetime.fromtimestamp(record["time"].timestamp(), tz=timezone.utc)
        local_dt = dt + timedelta(hours=8)
        record["extra"]["local_time"] = local_dt.strftime('%H:%M:%S,%f')[:-3]
        return "{time:YYYY-MM-DD HH:mm:ss,SSS}(CST {extra[local_time]}) - {level} - {message}\n"

logger.remove()
logger.add(sys.stdout, format=BeijingFormatter.format, level="INFO", colorize=True)

def mask_string(s: str) -> str:
    if not isinstance(s, str) or len(s) == 0:
        return '*'
    return s[0] + '*' * (len(s) - 1)

def mask_uid(uid: str) -> str:
    uid_str = str(uid)
    if len(uid_str) <= 2:
        return uid_str[0] + '*'
    return uid_str[:2] + '*' * (len(uid_str) - 2)

def execute_coin_task(bili, user_info, config):
    coins_to_add = int(config.get('COIN_ADD_NUM'))
    if coins_to_add <= 0:
        return True, "配置为0，跳过"
    
    notes = []
    coin_balance = int(user_info.get('money', 0) or 0)
    if coin_balance < 1:
        return False, f"提醒：硬币用完了（当前 {coin_balance} 枚），请补充硬币"
    coins_to_add = min(coins_to_add, 5)
    if coin_balance < coins_to_add:
        notes.append(f"硬币不足，当前只有 {coin_balance} 枚（今天想投 {coins_to_add} 枚）")
        coins_to_add = coin_balance

    # 本地补丁：按 B 站“今日投币经验”扣掉已投数量，重复运行/本地+云端都跑时不会多投
    today_exp = bili.get_today_coin_exp()
    if today_exp is not None:
        already = today_exp // 10
        if already >= coins_to_add:
            return True, f"今日已投币 {already} 枚，跳过"
        coins_to_add -= already

    source = config.get('COIN_VIDEO_SOURCE') or 'dynamic'
    if source == 'fav':
        media_id = str(config.get('COIN_FAV_MEDIA_ID') or '').strip()
        if not media_id:
            return False, "未设置收藏夹（请在设置里选择收藏夹）"
        video_list = []
        checked = 0
        already_coined = 0
        for pn in (1, 2, 3):
            page = bili.get_fav_videos(media_id, pn=pn)
            if not page:
                break
            for bvid in page:
                checked += 1
                if bili.check_video_coin_status(bvid):
                    already_coined += 1
                    continue
                video_list.append(bvid)
                if len(video_list) >= coins_to_add:
                    break
            if len(video_list) >= coins_to_add:
                break
        logger.info(f"收藏夹 {media_id}: 检查 {checked} 个视频，已投过 {already_coined} 个，可用 {len(video_list)} 个。")
        if not video_list:
            msg = f"收藏夹里的视频都已投过币了（已检查 {checked} 个），请更换收藏夹或投币来源"
            if notes:
                msg += "；" + "；".join(notes)
            return False, msg
    elif source == 'region':
        rid = str(config.get('COIN_REGION_RID') or '0').strip() or '0'
        video_list = bili.get_ranking_videos(rid)
        logger.info(f"获取分区 {rid} 排行榜视频作为投币目标。")
    elif source == 'ranking':
        video_list = bili.get_ranking_videos()
        logger.info("获取排行榜视频作为投币目标。")
    else:
        video_list = bili.get_dynamic_videos()
        logger.info("获取动态视频作为投币目标。")
        # 本地补丁：动态接口偶尔返回空/被风控，按 排行榜 -> 热门 依次兜底
        if not video_list:
            logger.warning("主视频源为空，尝试排行榜视频。")
            video_list = bili.get_ranking_videos()
        if not video_list:
            logger.warning("排行榜也为空，尝试热门视频。")
            video_list = bili.get_popular_videos()

    if not video_list:
        return False, "无法获取视频列表"

    added_coins = 0
    for bvid in video_list:
        if added_coins >= coins_to_add:
            break
        
        success, msg = bili.add_coin(bvid, 1, int(config.get('COIN_SELECT_LIKE')))
        if success:
            added_coins += 1
            logger.info(f"为视频 {bvid} 投币成功。")
        elif "已达到" in msg:
            logger.warning("今日投币上限已满，终止投币。")
            added_coins = config.get('COIN_ADD_NUM')
            break
        else:
            logger.warning(f"为视频 {bvid} 投币失败: {msg}")
            if "硬币不足" in msg:
                break

    if notes:
        return True, f"尝试投币，最终成功 {added_coins} 枚；" + "；".join(notes)
    return True, f"尝试投币，最终成功 {added_coins} 枚"

def run_all_tasks_for_account(bili, config):
    tasks_to_run = [task.strip() for task in config.get('TASK_CONFIG', '').split(',') if task.strip()]
    if not tasks_to_run:
        tasks_to_run = ['live_sign', 'manga_sign', 'share_video', 'add_coin']

    user_info = bili.get_user_info()
    if not user_info:
        return {'登录检查': (False, 'Cookie失效或网络问题')}, None
        
    masked_uname = mask_string(user_info.get('uname'))
    logger.info(f"账号名称: {masked_uname}")
    tasks_result = {}
    
    video_list = bili.get_dynamic_videos()
    bvid_for_task = video_list[0] if video_list else 'BV1GJ411x7h7'

    if 'share_video' in tasks_to_run:
        tasks_result['分享视频'] = bili.share_video(bvid_for_task)
    if 'live_sign' in tasks_to_run:
        tasks_result['直播签到'] = bili.live_sign()
    if 'manga_sign' in tasks_to_run:
        tasks_result['漫画签到'] = bili.manga_sign()
    if 'add_coin' in tasks_to_run:
        tasks_result['投币任务'] = execute_coin_task(bili, user_info, config)

    tasks_result['观看视频'] = bili.watch_video(bvid_for_task)

    return tasks_result, user_info

def sync_favorites(config):
    """大号/小号同名收藏夹视频同步（只添加、不删除）。"""
    cookie_2 = (config.get('BILIBILI_COOKIE_2') or '').strip()
    if not cookie_2:
        return []
    cookie_a = ((config.get('BILIBILI_COOKIE') or '').split('###')[0]).strip()
    if not cookie_a:
        return []
    a = BilibiliTask(cookie_a)
    b = BilibiliTask(cookie_2)

    pairs = []
    explicit = (config.get('FAV_SYNC_PAIRS') or '').strip()
    if explicit:
        for part in explicit.split(';'):
            if ':' in part:
                x, y = part.split(':', 1)
                if x.strip() and y.strip():
                    pairs.append((x.strip(), y.strip(), '（手动配对）'))
    fa = a.get_fav_folders()
    fb = b.get_fav_folders()
    if not fa or not fb:
        logger.warning("收藏夹同步：无法读取收藏夹列表，跳过同步")
        return []
    if not pairs:
        by_title = {}
        for f in fa:
            by_title[str(f.get('title') or '')] = f
        for f in fb:
            t = str(f.get('title') or '')
            m = by_title.get(t)
            if m:
                pairs.append((str(m.get('id')), str(f.get('id')), t))
    if not pairs:
        logger.warning("收藏夹同步：没有可匹配的收藏夹")
        return []

    def _folder_count(f):
        return int(f.get('media_count') if f.get('media_count') is not None else (f.get('count') or 0))
    count_a = {str(f.get('id')): _folder_count(f) for f in fa}
    count_b = {str(f.get('id')): _folder_count(f) for f in fb}
    max_pages = int(config.get('FAV_SYNC_MAX_PAGES') or 1)
    max_adds = int(config.get('FAV_SYNC_MAX_ADDS') or 10)
    add_delay = float(config.get('FAV_SYNC_ADD_DELAY') or 2.0)

    notes = []
    total_adds = 0
    for id_a, id_b, title in pairs:
        ca = count_a.get(id_a)
        cb = count_b.get(id_b)
        if ca is not None and cb is not None and ca == cb:
            logger.info(f"[收藏夹同步] {title}: 两边数量一致({ca})，跳过")
            continue
        items_a = a.get_fav_items(id_a, max_pages=max_pages)
        time.sleep(0.6)
        items_b = b.get_fav_items(id_b, max_pages=max_pages)
        time.sleep(0.6)
        if not items_a or not items_b:
            logger.warning(f"[收藏夹同步] {title}: 读取失败或为空（可能被风控），下次再试")
            continue
        set_a = {it['bvid'] for it in items_a}
        set_b = {it['bvid'] for it in items_b}
        to_b = [it for it in items_a if it['bvid'] not in set_b]
        to_a = [it for it in items_b if it['bvid'] not in set_a]
        n_ab = 0
        n_ba = 0
        banned = False
        for it in to_b:
            if total_adds >= max_adds:
                break
            ok, msg = b.add_fav(it.get('id'), id_b)
            if ok or '已经收藏' in str(msg) or '已收藏' in str(msg):
                n_ab += 1
                total_adds += 1
            else:
                logger.warning(f"[收藏夹同步] {title}: 小号→大号 添加 {it.get('bvid')} 失败: {msg}")
                if 'banned' in str(msg).lower() or '拦截' in str(msg) or '412' in str(msg):
                    banned = True
                    break
            time.sleep(add_delay)
        if not banned:
            for it in to_a:
                if total_adds >= max_adds:
                    break
                ok, msg = a.add_fav(it.get('id'), id_a)
                if ok or '已经收藏' in str(msg) or '已收藏' in str(msg):
                    n_ba += 1
                    total_adds += 1
                else:
                    logger.warning(f"[收藏夹同步] {title}: 大号→小号 添加 {it.get('bvid')} 失败: {msg}")
                    if 'banned' in str(msg).lower() or '拦截' in str(msg) or '412' in str(msg):
                        banned = True
                        break
                time.sleep(add_delay)
        line = f"[收藏夹同步] {title}: 小号→大号 {n_ab}/{len(to_b)} 个，大号→小号 {n_ba}/{len(to_a)} 个"
        logger.info(line)
        if n_ab or n_ba:
            notes.append(line)
        if banned:
            logger.warning("[收藏夹同步] 触发 B 站风控，本次停止同步，之后自动再试")
            notes.append("[收藏夹同步] 触发 B 站风控，本次停止同步")
            break
        if total_adds >= max_adds:
            logger.info(f"[收藏夹同步] 本次已添加 {total_adds} 个，达到单次上限，剩余留到下次")
            break
    return notes


def main():
    # ==================== 【核心修改点在这里】 ====================
    # 我们先用 .get() 获取值，如果值是空字符串，就用 or 操作符来选择默认值。
    # 这样既能处理"变量不存在"的情况，也能处理"变量存在但为空"的情况。
    config = {
        "BILIBILI_COOKIE": os.environ.get('BILIBILI_COOKIE'),
        "PUSH_PLUS_TOKEN": os.environ.get('PUSH_PLUS_TOKEN'),
        "TASK_CONFIG": os.environ.get('TASK_CONFIG') or 'live_sign,manga_sign,share_video,add_coin',
        "COIN_ADD_NUM": os.environ.get('COIN_ADD_NUM') or '1',
        "COIN_SELECT_LIKE": os.environ.get('COIN_SELECT_LIKE') or '1',
        "COIN_VIDEO_SOURCE": os.environ.get('COIN_VIDEO_SOURCE') or 'dynamic',
        "COIN_FAV_MEDIA_ID": os.environ.get('COIN_FAV_MEDIA_ID') or '',
        "COIN_REGION_RID": os.environ.get('COIN_REGION_RID') or '0',
        "BILIBILI_COOKIE_2": os.environ.get('BILIBILI_COOKIE_2') or '',
        "FAV_SYNC_PAIRS": os.environ.get('FAV_SYNC_PAIRS') or '',
        "FAV_SYNC_FORCE_ALL": os.environ.get('FAV_SYNC_FORCE_ALL') or '',
        "FAV_SYNC_MAX_PAGES": os.environ.get('FAV_SYNC_MAX_PAGES') or '',
        "FAV_SYNC_MAX_ADDS": os.environ.get('FAV_SYNC_MAX_ADDS') or '',
        "FAV_SYNC_ADD_DELAY": os.environ.get('FAV_SYNC_ADD_DELAY') or ''
    }
    # ============================================================
    
    if not config["BILIBILI_COOKIE"]:
        logger.error('环境变量 BILIBILI_COOKIE 未设置，程序终止')
        sys.exit(1)

    cookies = [c.strip() for c in config["BILIBILI_COOKIE"].split('###') if c.strip()]
    logger.info(f"检测到 {len(cookies)} 个账号，开始执行任务...")
    
    all_results = []
    any_failed = False  # 全局失败标志
    for i, cookie in enumerate(cookies, 1):
        masked_account_name = None
        logger.info(f"=== 账号{i} 任务完成情况 ===")
        bili = BilibiliTask(cookie)
        tasks_result, user_info = run_all_tasks_for_account(bili, config)
        final_user_info = bili.get_user_info() if user_info else None
        all_results.append({'account_index': i, 'tasks': tasks_result, 'user_info': final_user_info})

        # 账号任务成功标志
        account_failed = False
        valid_task_count = 0
        valid_success_count = 0

        # 任务日志输出
        for task_name, (success, msg) in tasks_result.items():
            if "push" in task_name or "推送" in task_name:
                continue
            level = logger.info if success else logger.error
            masked_account_name = mask_string(final_user_info.get('uname')) if final_user_info else f'账号{i}'
            if msg and any(k in msg for k in IGNORE_FAIL_KEYWORDS):
                level(f"[账号{i}] {task_name}: 跳过，原因: {msg}")
                continue  # 跳过统计
            # 统计有效任务
            valid_task_count += 1
            if success:
                valid_success_count += 1
                level(f"[账号{i}] {task_name}: 成功")
            else:
                level(f"[账号{i}] {task_name}: 失败，原因: {msg}")

        # 判断账号是否失败
        if not user_info or valid_task_count == 0 or valid_success_count == 0:
            account_failed = True

        # 用户信息分段输出
        logger.info(f"=== 账号{i} 用户信息 ===")
        if final_user_info:
            logger.info(f"用户名: {mask_string(final_user_info.get('uname'))}")
            logger.info(f"UID: {mask_uid(final_user_info.get('mid'))}")
            logger.info(f"等级: {final_user_info.get('level_info', {}).get('current_level')}")
            logger.info(f"经验: {final_user_info.get('level_info', {}).get('current_exp')}")
            logger.info(f"硬币: {final_user_info.get('money')}")
        else:
            logger.error("用户信息获取失败")
        logger.info(f"--- 账号 {masked_account_name} 任务执行完毕 ---")
        logger.info("-" * 40)

        if account_failed:
            any_failed = True

    # 大小号收藏夹同步（需要环境变量 BILIBILI_COOKIE_2）
    sync_notes = []
    try:
        sync_notes = sync_favorites(config)
    except Exception as e:
        logger.error(f"收藏夹同步异常: {e}")

    # 收藏夹视频都投过币 / 硬币不足 / 硬币用完了 等提醒：日志 + GitHub Actions 警告 + 推送
    reminders = []
    for res in all_results:
        for _task_name, (_success, _msg) in (res.get('tasks') or {}).items():
            if _msg and any(k in _msg for k in ('都投过币', '硬币用完了', '硬币不足')) and _msg not in reminders:
                reminders.append(_msg)
        _info = res.get('user_info') or {}
        try:
            if int(_info.get('money')) == 0:
                _note = f"[账号{res.get('account_index')}] 提醒：硬币用完了（余额 0 枚），请补充硬币"
                if _note not in reminders:
                    reminders.append(_note)
        except (TypeError, ValueError):
            pass
    for _r in reminders:
        logger.warning("提醒: " + _r)
        print("::warning title=B站投币提醒::" + _r)

    if config["PUSH_PLUS_TOKEN"] and all_results:
        logger.info('准备发送推送通知...')
        title = "Bilibili 任务通知"
        if reminders:
            title = "B站提醒：" + " / ".join(reminders)[:60]
        content = format_push_message(all_results)
        if reminders:
            content = "> **⚠️ 提醒**\n> " + "\n> ".join(reminders) + "\n\n" + content
        if sync_notes:
            content += "\n\n#### 收藏夹同步\n" + "\n".join("- " + n for n in sync_notes)
        send_to_pushplus(config["PUSH_PLUS_TOKEN"], title, content)
    else:
        logger.info('未配置 PUSH_PLUS_TOKEN，跳过推送。')

    # 所有账号执行完毕，统一输出最终执行结果
    if any_failed:
        logger.error("有账号任务执行失败，整个任务失败！")
        sys.exit(1)
    else:
        logger.info("所有账号任务全部成功！")
        sys.exit(0)

IGNORE_FAIL_KEYWORDS = ["未配置", "跳过", "已下线"]

if __name__ == '__main__':
    main()
