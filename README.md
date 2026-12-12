# SanGuoSha 2.3.2 local login

Run these commands from the project root. The gateway uses local MySQL on port 3306
with the configured database credentials `root` / `root`. It creates the
`accounts` and `login_sessions` tables in `sgs_2013` if needed.

```powershell
python -m pip install -r _server/requirements.txt
python _server/server.py create-account player1 --nickname Player1
python _server/server.py serve
```

The account command prompts for a game password. It stores a salted PBKDF2-SHA256
hash. Each authenticated connection has its own session row, including login,
last heartbeat and logout timestamps. An account stays online while any of its
sessions are active.

In another terminal, start the website.

```powershell
python -m http.server 8000 --bind 127.0.0.1 --directory _www
```

Open [index.html](http://127.0.0.1:8000/index.html) in Basilisk and choose area 1.
[Direct area 1 link](http://127.0.0.1:8000/index.html?server=1) skips area selection.
Use the game account created above. Run `python _server/server.py status` to
inspect active sessions and UTC timestamps.

## Client flow

- `SGSLoader.as` loads `FileVersion.xml`, the loader UI SWF and the wrapped
  `SanGuoSha.swf`. It unpacks the latter two and starts them with `loadBytes`.
- `GameLoader.as` loads the client and version config, preloader assets, CSS,
  area list, and both `simplified.sgsc` archives. Normal skins, cards, sounds
  and animations load in later stages.
- On area selection, Flash requests a socket policy on TCP 843 and connects to
  the area's game port. The gateway for area 1 listens on TCP 41000 and sends
  `SsClientVersionNtf` (232) followed by `DbsCcPrivilegedIpNtf`. The latter
  advances `GameLoader` to the original login form.
- `LoginUI.as` sends `ClientLoginReq`. `SocketClient.as` uses a 12-byte
  little-endian header, fixed-width GBK strings and AES-CFB128 payloads.
  `ClientLoginRep` confirms authentication and supplies a nickname and user ID.
- `SanGuoSha.as` requests the account profile and inventory after login. The
  gateway sends the stored profile and balances. For this client, 890 experience
  yields level 10. The profile window queries player details and achievements by
  nickname. Mode records live in `accounts.game_statistics`, using the group
  and field names in `player_profile.DETAIL`. Missing counters read as zero.
  Achievement entries contain `id`, `type` and an optional `detail`.
- The local SWF reads the account settings appended to a successful login
  reply and saves all three option tabs through 21410. The gateway also accepts
  the stock client's eight-byte privacy update. `accounts.game_settings` uses
  the browser defaults from `LocalConfiger` and `SkillOptionView`.
  Inventory is currently empty.
  Rooms, gameplay, guest accounts, and official web services are outside its scope.

## Missing assets

These requests returned 404 during the browser verification. The login and mode
selection screens still opened.

- `assets/skin/simplified/sound/sound_profession_guozhan.swf`
- `assets/Sound/BackGroundMusic01.mp3`
- `assets/ModeCommand/56.png`

The following 42 entries in `FileVersion.xml` were absent under `_www/220`.
The Guozhan sound SWF also appears in the list above.

```text
assets/skin/simplified/animation/runtime/FenXinAnimation_simplified.swf
assets/skin/simplified/animation/runtime/HunZiAnimation_simplified.swf
assets/skin/simplified/animation/runtime/LuanWu1Animation_simplified.swf
assets/skin/simplified/animation/runtime/LuanWu2Animation_simplified.swf
assets/skin/simplified/animation/runtime/NiePanAnimation_simplified.swf
assets/skin/simplified/animation/runtime/RuoYuAnimation_simplified.swf
assets/skin/simplified/animation/runtime/WuJiAnimation_simplified.swf
assets/skin/simplified/animation/runtime/YeYanAnimation_simplified.swf
assets/skin/simplified/animation/runtime/ZaoXianAnimation_simplified.swf
assets/skin/simplified/animation/runtime/ZhiJiAnimation_simplified.swf
assets/skin/simplified/animation/runtime/ZiLiAnimation_simplified.swf
assets/skin/simplified/card/card_classic_simplified.swf
assets/skin/simplified/generalSkin/caocao01_simplified.swf
assets/skin/simplified/generalSkin/caocao02_simplified.swf
assets/skin/simplified/generalSkin/caozhi01_simplified.swf
assets/skin/simplified/generalSkin/daqiao01_simplified.swf
assets/skin/simplified/generalSkin/huangyueying01_simplified.swf
assets/skin/simplified/generalSkin/liubei01_simplified.swf
assets/skin/simplified/generalSkin/liubei02_simplified.swf
assets/skin/simplified/generalSkin/luxun01_simplified.swf
assets/skin/simplified/generalSkin/lvbu01_simplified.swf
assets/skin/simplified/generalSkin/machao1_simplified.swf
assets/skin/simplified/generalSkin/simayi01_simplified.swf
assets/skin/simplified/generalSkin/sunquan01_simplified.swf
assets/skin/simplified/generalSkin/sunshangxiangonline01_simplified.swf
assets/skin/simplified/generalSkin/xiahoudun01_simplified.swf
assets/skin/simplified/generalSkin/xiaoqiao01_simplified.swf
assets/skin/simplified/generalSkin/zhangchunhua01_simplified.swf
assets/skin/simplified/generalSkin/zhenji01_simplified.swf
assets/skin/simplified/generalSkin/zhouyu01_simplified.swf
assets/skin/simplified/generalSkin/zhouyu02_simplified.swf
assets/skin/simplified/module/runtime/GuildFlags_simplified.swf
assets/skin/simplified/module/runtime/helpres_simplified.swf
assets/skin/simplified/sound/sound_classics_feng.swf
assets/skin/simplified/sound/sound_classics_guozhan.swf
assets/skin/simplified/sound/sound_classics_huo.swf
assets/skin/simplified/sound/sound_classics_lin.swf
assets/skin/simplified/sound/sound_classics_normal.swf
assets/skin/simplified/sound/sound_classics_other_merge.swf
assets/skin/simplified/sound/sound_classics_shan.swf
assets/skin/simplified/sound/sound_classics_yijiang.swf
assets/skin/simplified/sound/sound_profession_guozhan.swf
```

Additional local paths referenced in `Client.xml` were absent and were not
requested on the verified login path.

```text
config/global/sgs_verinfo.zip
config/global/rubbishfilter.zip
config/global/gs_dbs_fs_goodsbaseinfo.zip
config/global/client_goods_tips.zip
config/global/clientserverpub.zip
config/global/dbs_giftbag.zip
assets/Sound.swf
assets/Animation.swf
assets/wallpaper/
help.swf
```
