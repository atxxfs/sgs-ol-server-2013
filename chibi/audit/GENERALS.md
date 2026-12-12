# 武将的 Lua 决策入口索引

按 Python 注册表逐将列出 90 个定义，含隐藏身份、变身和模式专用形态。括号内是当前源码中可按技能名定位的 Lua 决策入口之一。仅有通用入口或未按同名注册的技能保留名称；同名关联不作为行为等价证据。武将技能的强制效果、觉醒与视为牌合法性还依赖 C++。逐事件结论见 [REPORT.md](REPORT.md)。

## standard

| 武将 ID | 技能及 Lua 定位 |
|---|---|
| caocao | jianxiong ([standard-ai.lua:2](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:2))、hujia ([standard-ai.lua:31](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:31)) |
| simayi | fankui ([standard-ai.lua:106](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:106))、guicai ([standard-ai.lua:157](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:157)) |
| xiahoudun | ganglie ([standard-ai.lua:101](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:101)) |
| zhangliao | tuxi ([standard-ai.lua:63](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:63)) |
| xuchu | luoyi ([standard-skill-ai.lua:594](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:594)) |
| guojia | tiandu ([standard-ai.lua:98](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:98))、yiji |
| zhenji | luoshen、qingguo |
| liubei | rende ([standard-skill-ai.lua:420](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:420))、jijiang ([standard-skill-ai.lua:334](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:334)) |
| guanyu | wusheng ([standard-skill-ai.lua:139](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:139)) |
| zhangfei | paoxiao |
| zhugeliang | guanxing、kongcheng |
| zhaoyun | longdan ([standard-skill-ai.lua:171](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:171)) |
| machao | tieji ([standard-ai.lua:123](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:123))、mashu |
| huangyueying | jizhi、qicai |
| sunquan | zhiheng ([standard-skill-ai.lua:520](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:520))、jiuyuan |
| ganning | qixi ([standard-skill-ai.lua:85](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:85)) |
| lumeng | keji |
| huanggai | kurou ([standard-skill-ai.lua:307](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:307)) |
| zhouyu | yingzi、fanjian ([standard-skill-ai.lua:202](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:202)) |
| daqiao | guose ([standard-skill-ai.lua:367](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:367))、liuli ([standard-ai.lua:128](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:128)) |
| luxun | qianxun、lianying |
| sunshangxiang | chujia ([sp-ai.lua:95](E:/CLionProjects/QSanguosha-Chibi/lua/ai/sp-ai.lua:95))、jieyin ([standard-skill-ai.lua:240](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:240))、xiaoji |
| huatuo | qingnang ([standard-skill-ai.lua:279](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:279))、jijiu |
| lubu | wushuang |
| diaochan | lijian ([standard-skill-ai.lua:620](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:620))、biyue、tuoqiao |
| zhibasunquan（隐藏） | zhiba ([mountain-ai.lua:384](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:384))、jiuyuan |
| wuxingzhuge（隐藏） | superguanxing、kongcheng |
| sujiang（隐藏） | 无 |
| sujiangf（隐藏） | 无 |

## wind

| 武将 ID | 技能及 Lua 定位 |
|---|---|
| xiahouyuan | shensu |
| caoren | jushou ([wind-ai.lua:6](E:/CLionProjects/QSanguosha-Chibi/lua/ai/wind-ai.lua:6)) |
| huangzhong | liegong ([wind-ai.lua:3](E:/CLionProjects/QSanguosha-Chibi/lua/ai/wind-ai.lua:3)) |
| weiyan | kuanggu |
| zhangjiao | guidao ([wind-ai.lua:128](E:/CLionProjects/QSanguosha-Chibi/lua/ai/wind-ai.lua:128))、leiji ([wind-ai.lua:9](E:/CLionProjects/QSanguosha-Chibi/lua/ai/wind-ai.lua:9))、huangtian ([wind-ai.lua:185](E:/CLionProjects/QSanguosha-Chibi/lua/ai/wind-ai.lua:185)) |
| zhoutai | buqu ([wind-ai.lua:202](E:/CLionProjects/QSanguosha-Chibi/lua/ai/wind-ai.lua:202)) |
| xiaoqiao | hongyan、tianxiang |
| yuji | guhuo |

## fire

| 武将 ID | 技能及 Lua 定位 |
|---|---|
| xunyu | quhu ([fire-ai.lua:25](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-ai.lua:25))、jieming ([fire-ai.lua:84](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-ai.lua:84)) |
| dianwei | qiangxi ([fire-ai.lua:114](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-ai.lua:114)) |
| wolong | huoji ([fire-skill-ai.lua:34](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-skill-ai.lua:34))、kanpo、bazhen ([fire-ai.lua:4](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-ai.lua:4)) |
| pangtong | lianhuan ([fire-skill-ai.lua:4](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-skill-ai.lua:4))、niepan ([fire-ai.lua:7](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-ai.lua:7)) |
| taishici | tianyi ([fire-skill-ai.lua:102](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-skill-ai.lua:102)) |
| yuanshao | luanji ([fire-skill-ai.lua:177](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-skill-ai.lua:177))、xueyi |
| shuangxiong | shuangxiong ([fire-ai.lua:164](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-ai.lua:164)) |
| pangde | mengjin ([fire-ai.lua:106](E:/CLionProjects/QSanguosha-Chibi/lua/ai/fire-ai.lua:106))、mashu |

## forest

| 武将 ID | 技能及 Lua 定位 |
|---|---|
| caopi | xingshang ([thicket-ai.lua:47](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-ai.lua:47))、fangzhu ([thicket-ai.lua:65](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-ai.lua:65))、songwei ([thicket-ai.lua:102](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-ai.lua:102)) |
| xuhuang | duanliang ([thicket-skill-ai.lua:34](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-skill-ai.lua:34)) |
| menghuo | huoshou、zaiqi ([thicket-ai.lua:2](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-ai.lua:2)) |
| zhurong | juxiang、lieren ([thicket-ai.lua:162](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-ai.lua:162)) |
| sunjian | yinghun ([thicket-ai.lua:7](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-ai.lua:7)) |
| lusu | haoshi ([thicket-ai.lua:139](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-ai.lua:139))、dimeng ([thicket-skill-ai.lua:65](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-skill-ai.lua:65)) |
| jiaxu | wansha、weimu、luanwu ([thicket-skill-ai.lua:103](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-skill-ai.lua:103)) |
| dongzhuo | jiuchi ([thicket-skill-ai.lua:4](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-skill-ai.lua:4))、roulin、benghuai、baonue ([thicket-ai.lua:107](E:/CLionProjects/QSanguosha-Chibi/lua/ai/thicket-ai.lua:107)) |

## mountain

| 武将 ID | 技能及 Lua 定位 |
|---|---|
| zhanghe | qiaobian ([mountain-ai.lua:67](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:67)) |
| dengai | tuntian ([mountain-ai.lua:241](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:241))、zaoxian |
| liushan | xiangle、fangquan ([mountain-ai.lua:244](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:244))、ruoyu |
| jiangwei | tiaoxin ([mountain-ai.lua:311](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:311))、zhiji ([mountain-ai.lua:374](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:374)) |
| sunce | jiang、hunzi、suncezhiba |
| erzhang | zhijian ([mountain-ai.lua:193](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:193))、guzheng ([mountain-ai.lua:168](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:168)) |
| caiwenji | beige ([mountain-ai.lua:162](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:162))、duanchang、guixiang ([sp-ai.lua:100](E:/CLionProjects/QSanguosha-Chibi/lua/ai/sp-ai.lua:100)) |
| zuoci | huashen ([mountain-ai.lua:460](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:460))、xinsheng |
| zuocif（隐藏） | huashen ([mountain-ai.lua:460](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:460))、xinsheng |

## god

| 武将 ID | 技能及 Lua 定位 |
|---|---|
| shenguanyu | wushen ([god-ai.lua:48](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:48))、wuhun |
| shenlumeng | shelie ([god-ai.lua:7](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:7))、gongxin ([god-ai.lua:12](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:12)) |
| shenzhouyu | qinyin ([god-ai.lua:210](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:210))、greatyeyan ([god-ai.lua:341](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:341))、mediumyeyan ([god-ai.lua:310](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:310))、smallyeyan ([god-ai.lua:283](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:283)) |
| shenzhugeliang | qixing ([god-ai.lua:77](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:77))、kuangfeng ([god-ai.lua:94](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:94))、dawu ([god-ai.lua:133](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:133)) |
| shencaocao | guixin ([god-ai.lua:4](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:4))、feiying |
| shenlubu | kuangbao、wumou ([god-ai.lua:41](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:41))、wuqian ([god-ai.lua:163](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:163))、shenfen ([god-ai.lua:200](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:200)) |
| shenzhaoyun | juejing、longhun |
| shensimayi | renjie、baiyin、lianpo ([god-ai.lua:366](E:/CLionProjects/QSanguosha-Chibi/lua/ai/god-ai.lua:366)) |

## sp

| 武将 ID | 技能及 Lua 定位 |
|---|---|
| yangxiu | jilei、danlao |
| gongsunzan | yicong |
| yuanshu | yongsi、weidi |
| sp_diaochan（隐藏） | lijian ([standard-skill-ai.lua:620](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:620))、biyue、xuwei |
| sp_sunshangxiang（隐藏） | jieyin ([standard-skill-ai.lua:240](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:240))、xiaoji |
| shenlvbu1（隐藏） | mashu、wushuang |
| shenlvbu2（隐藏） | mashu、wushuang、xiuluo ([sp-ai.lua:82](E:/CLionProjects/QSanguosha-Chibi/lua/ai/sp-ai.lua:82))、shenwei、shenji |
| sp_guanyu | wusheng ([standard-skill-ai.lua:139](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-skill-ai.lua:139))、danji |
| sp_caiwenji（隐藏） | beige ([mountain-ai.lua:162](E:/CLionProjects/QSanguosha-Chibi/lua/ai/mountain-ai.lua:162))、duanchang |
| sp_machao（隐藏） | mashu、tieji ([standard-ai.lua:123](E:/CLionProjects/QSanguosha-Chibi/lua/ai/standard-ai.lua:123)) |

## yjcm

| 武将 ID | 技能及 Lua 定位 |
|---|---|
| caozhi | luoying、jiushi ([yjcm-ai.lua:18](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-ai.lua:18)) |
| yujin | yizhong |
| xushu | wuyan、jujian ([yjcm-ai.lua:224](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-ai.lua:224)) |
| masu | xinzhan ([yjcm-skill-ai.lua:81](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-skill-ai.lua:81))、huilei |
| fazheng | enyuan、xuanhuo ([yjcm-ai.lua:91](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-ai.lua:91)) |
| lingtong | xuanfeng ([yjcm-ai.lua:70](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-ai.lua:70)) |
| xusheng | pojun ([yjcm-ai.lua:2](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-ai.lua:2)) |
| wuguotai | ganlu ([yjcm-ai.lua:150](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-ai.lua:150))、buyi ([yjcm-ai.lua:51](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-ai.lua:51)) |
| chengong | zhichi、mingce ([yjcm-ai.lua:315](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-ai.lua:315)) |
| gaoshun | xianzhen ([yjcm-skill-ai.lua:5](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-skill-ai.lua:5))、jiejiu ([yjcm-ai.lua:24](E:/CLionProjects/QSanguosha-Chibi/lua/ai/yjcm-ai.lua:24)) |
