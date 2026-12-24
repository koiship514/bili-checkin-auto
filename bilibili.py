import requests
from loguru import logger

class BilibiliTask:
    def __init__(self, cookie):
        self.cookie = cookie
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/86.0.4240.198 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Referer': 'https://www.bilibili.com/',
            'Cookie': cookie
        }
        self.csrf = self._get_csrf()

    def _get_csrf(self):
        for item in self.cookie.split(';'):
            if item.strip().startswith('bili_jct'):
                return item.split('=')[1]
        return None

    def get_user_info(self):
        url = 'https://api.bilibili.com/x/web-interface/nav'
        try:
            res = requests.get(url, headers=self.headers)
            res.raise_for_status()
            data = res.json()
            if data['code'] == 0:
                return data['data']
            logger.warning(f"获取用户信息失败: {data.get('message')}")
            return None
        except Exception as e:
            logger.error(f"请求用户信息API异常: {e}")
            return None


    
    def get_dynamic_videos(self):
        url = 'https://api.bilibili.com/x/web-interface/dynamic/region?ps=5&rid=1'
        try:
            res = requests.get(url, headers=self.headers)
            res.raise_for_status()
            data = res.json()
            if data['code'] == 0:
                archives = data.get('data', {}).get('archives', []) or []
                return [video['bvid'] for video in archives]
            logger.warning(f"请求动态视频API失败: code={data.get('code')} message={data.get('message')}")
            return []
        except Exception as e:
            logger.error(f"请求动态视频API异常: {e}")
            return []

    def get_ranking_videos(self, rid='0'):
        url = f'https://api.bilibili.com/x/web-interface/ranking/v2?rid={rid}&type=all'
        try:
            res = requests.get(url, headers=self.headers)
            res.raise_for_status()
            data = res.json()
            if data['code'] == 0:
                return [video['bvid'] for video in data.get('data', {}).get('list', [])]
            logger.warning(f"请求排行榜视频API失败: code={data.get('code')} message={data.get('message')}")
            return []
        except Exception as e:
            logger.error(f"请求排行榜视频API异常: {e}")
            return []

    def get_fav_folders(self):
        info = self.get_user_info()
        mid = str(info.get('mid')) if info else ''
        if not mid:
            logger.warning("无法获取用户 UID，读取收藏夹列表失败。")
            return []
        url = f'https://api.bilibili.com/x/v3/fav/folder/created/list-all?up_mid={mid}'
        try:
            res = requests.get(url, headers=self.headers)
            res.raise_for_status()
            data = res.json()
            if data['code'] == 0:
                return data.get('data', {}).get('list', []) or []
            logger.warning(f"请求收藏夹列表失败: code={data.get('code')} message={data.get('message')}")
            return []
        except Exception as e:
            logger.error(f"请求收藏夹列表异常: {e}")
            return []

    def get_fav_videos(self, media_id, ps=20, pn=1):
        url = f'https://api.bilibili.com/x/v3/fav/resource/list?media_id={media_id}&pn={pn}&ps={ps}&platform=web'
        try:
            res = requests.get(url, headers=self.headers)
            res.raise_for_status()
            data = res.json()
            if data['code'] == 0:
                medias = data.get('data', {}).get('medias', []) or []
                return [m['bvid'] for m in medias if m.get('bvid')]
            logger.warning(f"请求收藏夹视频失败: code={data.get('code')} message={data.get('message')}")
            return []
        except Exception as e:
            logger.error(f"请求收藏夹视频异常: {e}")
            return []

    def get_fav_ids(self, media_id):
        """一次请求获取收藏夹全部视频（含 aid 与 bvid）。"""
        url = f'https://api.bilibili.com/x/v3/fav/resource/ids?media_id={media_id}'
        try:
            res = requests.get(url, headers=self.headers)
            res.raise_for_status()
            data = res.json()
            if data.get('code') == 0:
                out = []
                for x in data.get('data') or []:
                    if x.get('bvid'):
                        out.append({'bvid': x.get('bvid'), 'id': x.get('id')})
                return out
            logger.warning(f"请求收藏夹ID列表失败: code={data.get('code')} message={data.get('message')}")
            return []
        except Exception as e:
            logger.error(f"请求收藏夹ID列表异常: {e}")
            return []

    def get_fav_items(self, media_id, ps=20, max_pages=60):
        """读取收藏夹全部视频（含 aid），返回 [{bvid, id, title}, ...]。"""
        items = []
        for pn in range(1, max_pages + 1):
            url = (f'https://api.bilibili.com/x/v3/fav/resource/list?media_id={media_id}'
                   f'&pn={pn}&ps={ps}&platform=web&order=mtime')
            try:
                res = requests.get(url, headers=self.headers)
                res.raise_for_status()
                data = res.json()
            except Exception as e:
                logger.error(f"请求收藏夹内容异常: {e}")
                break
            if data.get('code') != 0:
                logger.warning(f"请求收藏夹内容失败: code={data.get('code')} message={data.get('message')}")
                break
            page = data.get('data') or {}
            medias = page.get('medias') or []
            for m in medias:
                if m.get('bvid'):
                    items.append({'bvid': m.get('bvid'), 'id': m.get('id'),
                                  'title': m.get('title', '')})
            if not page.get('has_more') or not medias:
                break
        return items

    def add_fav(self, rid, media_id):
        """把视频（aid）收藏到指定收藏夹。"""
        if not self.csrf:
            return False, "Bili_jct(csrf) 未找到"
        url = 'https://api.bilibili.com/x/v3/fav/resource/deal'
        data = {
            'rid': str(rid),
            'type': '2',
            'add_media_ids': str(media_id),
            'del_media_ids': '',
            'csrf': self.csrf,
        }
        try:
            res = requests.post(url, headers=self.headers, data=data)
            body = res.json()
            if body.get('code') == 0:
                return True, "收藏成功"
            return False, body.get('message', '收藏失败')
        except Exception as e:
            return False, str(e)

    def get_popular_videos(self):
        url = 'https://api.bilibili.com/x/web-interface/popular?ps=5&pn=1'
        try:
            res = requests.get(url, headers=self.headers)
            res.raise_for_status()
            data = res.json()
            if data['code'] == 0:
                return [video['bvid'] for video in data.get('data', {}).get('list', [])]
            logger.warning(f"请求热门视频API失败: code={data.get('code')} message={data.get('message')}")
            return []
        except Exception as e:
            logger.error(f"请求热门视频API异常: {e}")
            return []

    def get_today_coin_exp(self):
        """今日投币已获得的经验（每投 1 枚 +10，上限 50）；取不到返回 None。"""
        url = 'https://api.bilibili.com/x/web-interface/coin/today/exp'
        try:
            res = requests.get(url, headers=self.headers)
            res.raise_for_status()
            data = res.json()
            if data.get('code') == 0:
                value = data.get('data')
                if isinstance(value, dict):
                    return int(value.get('exp', 0) or 0)
                return int(value or 0)
            return None
        except Exception:
            return None

    def check_video_coin_status(self, bvid):
        url = f'https://api.bilibili.com/x/web-interface/archive/coins?bvid={bvid}'
        try:
            res = requests.get(url, headers=self.headers)
            res.raise_for_status()
            data = res.json()
            if data['code'] == 0:
                return data['data']['multiply'] > 0
            return False
        except Exception:
            return False

    def add_coin(self, bvid, num=1, select_like=1):
        if not self.csrf: return False, "Bili_jct(csrf) 未找到"
        url = 'https://api.bilibili.com/x/web-interface/coin/add'
        data = {'bvid': bvid, 'multiply': num, 'select_like': select_like, 'csrf': self.csrf}
        try:
            res = requests.post(url, headers=self.headers, data=data)
            data = res.json()
            if data['code'] == 0:
                return True, "投币成功"
            return False, data.get('message', '投币失败')
        except Exception as e:
            return False, str(e)
            
    def share_video(self, bvid):
        if not self.csrf: return False, "Bili_jct(csrf) 未找到"
        url = 'https://api.bilibili.com/x/web-interface/share/add'
        data = {'bvid': bvid, 'csrf': self.csrf}
        try:
            res = requests.post(url, headers=self.headers, data=data)
            data = res.json()
            if data['code'] == 0:
                return True, "分享成功"
            return False, data.get('message', '分享失败')
        except Exception as e:
            return False, str(e)

    def watch_video(self, bvid):
        url = 'https://api.bilibili.com/x/click-interface/web/heartbeat'
        data = {'bvid': bvid, 'played_time': 30, 'csrf': self.csrf}
        try:
            res = requests.post(url, headers=self.headers, data=data)
            data = res.json()
            if data['code'] == 0:
                return True, "观看成功"
            return False, data.get('message', '观看失败')
        except Exception as e:
            return False, str(e)
            
    def live_sign(self):
        url = 'https://api.live.bilibili.com/xlive/web-ucenter/v1/sign/DoSign'
        try:
            res = requests.get(url, headers=self.headers)
            data = res.json()
            if data['code'] == 0:
                return True, data.get('data', {}).get('text', '直播签到成功')
            return False, data.get('message', '直播签到失败')
        except Exception as e:
            return False, str(e)

    def manga_sign(self):
        url = 'https://manga.bilibili.com/twirp/activity.v1.Activity/ClockIn'
        try:
            res = requests.post(url, headers=self.headers, data={'platform': 'ios'})
            data = res.json()
            if data['code'] == 0:
                return True, "漫画签到成功"
            return False, data.get('message', '漫画签到失败')
        except Exception as e:
            return False, str(e)
