# chibi 与 AS3 对局逻辑对接核查

**结论：可以复用两端已有的大部分对局逻辑，但单加协议不能覆盖服务端全集。** 160 张实体牌能一一对应，许多武将也有相应的选择器和显示处理。已发现服务端合法动作与实际结算不一致、两端同名技能效果不同、服务端有将或技能而客户端无对应入口，以及引擎在结算途中缺少客户端必须看见的数据。下面的“对应”指找到了具体实现；未逐技能运行 Flash 客户端。

## 范围与模式

从 Python 的 `MODES`、`Game.general_pool`、`cards.deck` 和八个武将包出发。客户端核对 `_www/220/config` 下两份 simplified.sgsc 中的 Modes.xml、Cards.xml、GeneralCards.xml、Skills.xml，以及 AS3 的武将构造函数、技能类、操作选择器、协议读写和桌面处理。仅列服务端拥有的内容。90 个定义含变身和隐藏形态，共 171 项初始技能挂载、153 个不同的初始技能名；另核对觉醒和借用入口。现有 chibi/audit 的 Lua 对照不作为 AS3 一致性证据。

| 引擎模式 | AS3 及大厅入口 | 可对应的对局和差异 |
|---|---|---|
| 05p | Model 5 标准、16 军争，Python 大厅均开放 | 1 主、1 忠、2 反、1 内。标准房用标准和 EX 的 108 张，军争 160 张。标准房引擎只选 standard 包非隐藏将，而客户端模式说明另列风、SP、一将。以 Python 将池为准时须由服务端发候选。 |
| 08p | Model 1 标准、15 军争，均开放 | 1 主、2 忠、4 反、1 内。双内选项将一反改为内奸。两种牌库同上。identity 的军争将池只手动排除虎牢两形态，隐藏标记本身不阻止被发给玩家。 |
| 04_1v3 | AS3 Model 17，Python 大厅 SECTIONS/CAPACITY 未列 17 | 引擎有 1 对 3、158 张无闪电、两形态吕布、交替行动、重整和武器重铸。AS3 的 TableGameArea 有变身、重铸、重整、洗牌提示分支。引擎仅存死者 HP/手牌和轮次，AS3 重整消息另收 RestCount、Alive。虎牢选将池含标准、风包中的素将，见下表。还须明确洗牌计数口径：客户端有 shuffleCount == 3 的提示，引擎第二次需要重洗时结束；提示分支本身不足以确定线上胜负规则。 |

大厅的 `Room` 已持有 `Game`，`Lobby.start` 调用 `assign_roles`，按新座序发送 21207、21208、21223。当前网络路径停在 roles_assigned。选将、发牌和行动属于之后的 Game.start/step。目前真人默认 controller 为本地 input，AI 为 SmartAI。双方都经过 choose 和同一结算引擎；AI 可以直接返回选项，但它的出牌、受伤、取牌和公开展示也须发给在场真人。[大厅](../../lobby.py) · [引擎](../engine.py) · [桌面处理](../../../table/TableGameArea.as)

## 从一次操作到显示

| 环节 | AS3 实际消费或发出的信息 | chibi 已有能力与要补的内容 |
|---|---|---|
| 开局 | 选将询问、候选将 ID、选将结果、选神势力、座次、公开主公和本人身份 | Game.start 同步向 controller 询问 general/kingdom，再发初手。网络房需把一局暂停在指定座位，恢复后继续。主公与每位观察者可见的身份不同。 |
| 出牌 | TableSelfSeatUI 发 PubGsCUseCard，含实体 CardID、目标座列表、参数。PubGsCUseSpell 另含技能 ID、实体成本、目标、技能持有座及将 ID。 | legal_actions 可校验真人选择；物理牌、视为牌和主动技要分别映射。普通 @ 技往往先选目标再在 activate 中选成本，AS3 一次提交的成本须在随后询问中按当前合法性消费。 |
| 响应 | GsCRoleOptNtf 开出牌/弃牌，GsCTriggerSpellEnq 提供来源座、目标座、源技能、所问技能；改判、拼点、质疑、观星另有专用操作。 | Game.choose 能停在嵌套调用处并验证返回值。常规 response 只给名字过滤后的选项和 target；没有选项会立即返回。缺少展示上下文时要在对应的规则分支发事件。 |
| 结果 | PubGsCMoveCard 读来源区、目的区、位置、技能、总张数及实际附带的 ID 数。桌面还接收用牌、伤害、阶段、标记、死亡、重整和结束消息。 | Game.emit 是武将包规则分派；Game.history 只有部分阶段、使用、伤害和死亡。draw 直接 append，拼点结束即清桌，缔盟交换列表，判定的替换也是中间态。只比较 step 前后快照会丢失展示顺序、原因以及有权看牌的座位。 |
| 专用窗口 | 五谷公开牌组；观星仅操作者可见；攻心仅指定人看他人手牌；遗计按被观看的实体牌 ID 分配。 | 需要在引擎持有真实牌组时分座发消息。攻心在目标没有红桃时仍须让操作者看到全手牌；choose 空选项直接返回，单独包装 controller 无法实现这一点。 |

例如，普通杀可沿“使用杀 → 目标求闪 → 打出闪或结算伤害 → 移牌/体力更新”映射。护驾介入时还有主公发动、魏将应答、主公视为打出闪三种角色行为。只广播一个最终 HP 无法告诉客户端是哪张闪、谁打的、是否还需第二张。多来源伤害、临时技能、改判同样依赖过程。[客户端出牌](../../../table/playerseat/TableSelfSeatUI.as) · [用技能](../../../protocol/game/PubGsCUseSpell.as) · [移牌](../../../protocol/game/PubGsCMoveCard.as) · [服务端动作](../actions.py)

## 实体牌与结算

按包和（AS3 类、花色、点数）比较多重集合，客户端 CardID 1 至 160 中的标准 104、EX 4、军争 52 分别与 Python 相等。重复同名同花色点数牌须占用不同 ID，且整局保持绑定。例如 Python 0 是黑桃 7 杀，对应 AS3 85；AS3 1 是方块 A 决斗。`NormalCard.GetInstance` 按配置 ID 查类并缓存。下表列的是每种牌的所有实体客户端 ID。每行的技能链接指向 AS3 中控制该牌操作或反馈的类。

| Python | 实体牌类 / 技能 | 实体 CardID | 逻辑对照 |
|---|---|---|---|
| slash | [杀](../../../cards/normal/Sha.as) / [Sha](../../../cards/skill/Sha.as) | 6, 7, 8, 9, 10, 26, 36, 49, 50, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 73, 74, 75, 76, 85, 86, 87, 88, 99, 100, 101 | 选攻击范围内目标、扣次数、逐人求闪和伤害；次数、距离、多目标与出牌来源均需同步。借刀或追杀打出的实体离开桌面过早会影响奸雄。 |
| jink | [闪](../../../cards/normal/Shan.as) / [Shan](../../../cards/skill/Shan.as) | 2, 11, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 28, 39, 41, 116, 117, 119, 120, 127, 128, 129, 131, 132 | 只在响应窗口提交；八卦、倾国、龙胆都能供闪。无双时一次回应一张，第一张成功也须保留反馈。 |
| peach | [桃](../../../cards/normal/Tao.as) / [Tao](../../../cards/skill/Tao.as) | 25, 42, 43, 45, 46, 47, 48, 51, 113, 114, 123, 124 | 出牌阶段自疗与濒死救援分支均有。须区分回复来源、实际回复量和死亡前的连续求桃。 |
| fire_slash | [火杀](../../../cards/normal/jun/HuoSha.as) / [HuoSha](../../../cards/skill/jun/HuoSha.as) | 112, 115, 118, 125, 126 | 火属性由杀的属性派生；结算含藤甲、狂风、大雾及连环伤害。 |
| thunder_slash | [雷杀](../../../cards/normal/jun/LeiSha.as) / [LeiSha](../../../cards/skill/jun/LeiSha.as) | 138, 139, 140, 141, 142, 152, 153, 154, 155 | 雷属性由杀的属性派生；横置状态及多人的依次掉血须单独广播。 |
| analeptic | [酒](../../../cards/normal/jun/Jiu.as) / [Jiu](../../../cards/skill/jun/Jiu.as) | 130, 137, 143, 150, 156 | 本回合加成与濒死自救是两条路径；前者记录 drank，后者由 check_hp 直接回复。 |
| duel | [决斗](../../../cards/normal/JueDou.as) / [JueDou](../../../cards/skill/JueDou.as) | 1, 53, 79 | 双方轮流响应杀，无双修改张数；需显示决斗的使用者和每次实际应答者。 |
| snatch | [顺手牵羊](../../../cards/normal/ShunShouQianYang.as) / [ShunShouQianYang](../../../cards/skill/ShunShouQianYang.as) | 3, 4, 81, 82, 89 | 选有牌的目标，再选手牌暗位、明装备或判定区。选暗位后服务端随机取牌。 |
| dismantlement | [过河拆桥](../../../cards/normal/GuoHeChaiQiao.as) / [GuoHeChaiQiao](../../../cards/skill/GuoHeChaiQiao.as) | 38, 68, 69, 90, 94, 95 | 可拆手牌、装备或判定牌；弃牌与获得牌的目的区不同，涉及失牌触发。 |
| collateral | [借刀杀人](../../../cards/normal/JieDaoShaRen.as) / [JieDaoShaRen](../../../cards/skill/JieDaoShaRen.as) | 77, 78 | 两名目标有顺序，第一人须有武器，第二人在其范围内；代出杀走 respond 再 slash。此处实体已进弃牌堆，奸雄只从桌面拿牌。 |
| fire_attack | [火攻](../../../cards/normal/jun/HuoGong.as) / [HuoGong](../../../cards/skill/jun/HuoGong.as) | 110, 111, 133 | 选有手牌者、展示手牌、来源按同花色支付再造成火伤；火攻选牌回调没有把展示牌显式传给来源，选择器须知道被展示的牌。 |
| iron_chain | [铁索连环](../../../cards/normal/jun/TieSuoLianHuan.as) / [TieSuoLianHuan](../../../cards/skill/jun/TieSuoLianHuan.as) | 145, 146, 157, 158, 159, 160 | 规则差异：客户端普通使用可选 0–2 人；Python 生成双目标，实际结算只取第一人。零目标重铸独立可用，庞统连环共用此缺陷。 |
| ex_nihilo | [无中生有](../../../cards/normal/WuZhongShengYou.as) / [WuZhongShengYou](../../../cards/skill/WuZhongShengYou.as) | 33, 34, 35, 37 | 以自己为受益者，可被无懈，随后摸两张；抽牌没有逐张的客户端事件。 |
| nullification | [无懈可击](../../../cards/normal/WuXieKeJi.as) / [WuXieKeJi](../../../cards/skill/WuXieKeJi.as) | 64, 65, 102, 106, 109, 121, 147 | 有可反复反制的逐座响应循环；询问上下文仅有受益目标及好坏原因，源技能、源座、被反制层级需补给客户端。 |
| amazing_grace | [五谷丰登](../../../cards/normal/WuGuFengDeng.as) / [WuGuFengDeng](../../../cards/skill/WuGuFengDeng.as) | 29, 30 | 亮出等同目标数的牌，依序选牌并清理剩余牌。需要公开同一组牌和每一次选择。 |
| god_salvation | [桃园结义](../../../cards/normal/TaoYuanJieYi.as) / [TaoYuanJieYi](../../../cards/skill/TaoYuanJieYi.as) | 40 | 依序处理受伤角色的无懈与回复；满血跳过。 |
| savage_assault | [南蛮入侵](../../../cards/normal/NanManRuQin.as) / [NanManRuQin](../../../cards/skill/NanManRuQin.as) | 72, 91, 98 | 逐人求杀；祸首改变伤害来源，巨象和藤甲免疫。客户端要分别显示用牌人与伤害来源。 |
| archery_attack | [万箭齐发](../../../cards/normal/WanJianQiFa.as) / [WanJianQiFa](../../../cards/skill/WanJianQiFa.as) | 27 | 逐人求闪与结算，藤甲免疫；乱击的两张成本要保留。 |
| lightning | [闪电](../../../cards/normal/ShanDian.as) / [ShanDian](../../../cards/skill/ShanDian.as) | 92, 105 | 判定区倒序处理，无懈或未命中时转移，命中造成无来源雷伤；虎牢牌库去掉两张。 |
| indulgence | [乐不思蜀](../../../cards/normal/LeBuSiShu.as) / [LeBuSiShu](../../../cards/skill/LeBuSiShu.as) | 32, 71, 97 | 实体进判定区，非红桃跳过出牌；国色时须保留原牌及虚拟牌名。 |
| supply_shortage | [兵粮寸断](../../../cards/normal/jun/BingLiangCunDuan.as) / [BingLiangCunDuan](../../../cards/skill/jun/BingLiangCunDuan.as) | 144, 151 | 距离、重复判定区与断粮视为牌均有限制；非梅花跳摸牌。 |
| crossbow | [诸葛连弩](../../../cards/normal/ZhuGeLianNu.as) / [ZhuGeLianNu](../../../cards/skill/ZhuGeLianNu.as) | 14, 66 | 装备后解除杀次数限制；作为转化成本时，动作枚举排除该武器的连弩效果。 |
| double_sword | [雌雄双股剑](../../../cards/normal/CiXiongShuangGuJian.as) / [CiXiongShuangGuJian](../../../cards/skill/CiXiongShuangGuJian.as) | 80 | 异性目标弃手牌或使用者摸牌，需两方不同内容的询问。 |
| qinggang_sword | [青釭剑](../../../cards/normal/QingGangJian.as) / [QingGangJian](../../../cards/skill/QingGangJian.as) | 84 | 杀结算中忽略防具，八卦响应也受此开关控制。 |
| blade | [青龙偃月刀](../../../cards/normal/QingLongYanYueDao.as) / [QingLongYanYueDao](../../../cards/skill/QingLongYanYueDao.as) | 96 | 闪后可追杀。respond 在追杀造成伤害前清理实体牌，影响奸雄取得该牌。 |
| spear | [丈八蛇矛](../../../cards/normal/ZhangBaSheMao.as) / [ZhangBaSheMao](../../../cards/skill/ZhangBaSheMao.as) | 103 | 两张手牌转杀，实体 ID、视为名与技能来源均需传递。 |
| axe | [贯石斧](../../../cards/normal/GuanShiFu.as) / [GuanShiFu](../../../cards/skill/GuanShiFu.as) | 5 | 闪后可弃两张牌强制命中。服务端逐张收成本，排除装备中的斧本身。 |
| halberd | [方天画戟](../../../cards/normal/FangTianHuaJi.as) / [FangTianHuaJi](../../../cards/skill/FangTianHuaJi.as) | 12 | 最后手牌作杀时增加可选目标数，逐目标解杀；需与天义、神戟等叠加条件核对。 |
| kylin_bow | [麒麟弓](../../../cards/normal/QiLinGong.as) / [QiLinGong](../../../cards/skill/QiLinGong.as) | 44 | 杀命中后可选目标的装备马弃掉，结算中可触发失装技能。 |
| ice_sword | [寒冰剑](../../../cards/normal/ex/HanBingJian.as) / [HanBingJian](../../../cards/skill/ex/HanBingJian.as) | 108 | 可以替换伤害为两次选弃牌，与触发伤害的技能有不同后续。 |
| guding_blade | [古锭刀](../../../cards/normal/jun/GuDingDao.as) / [GuDingDao](../../../cards/skill/jun/GuDingDao.as) | 135 | 检查目标空手时加伤，需以实际结算时的手牌数为准。 |
| fan | [朱雀羽扇](../../../cards/normal/jun/ZhuQueYuShan.as) / [ZhuQueYuShan](../../../cards/skill/jun/ZhuQueYuShan.as) | 122 | 普通杀可改火。Python 在 slash 内逐目标询问，仅改变局部 nature；多目标时可能出现同一张杀各目标属性不同，需核对 AS3 的整张火杀表示。 |
| eight_diagram | [八卦阵](../../../cards/normal/BaGuaZhen.as) / [BaGuaZhen](../../../cards/skill/BaGuaZhen.as) | 67, 93 | 求闪时判定，红色视为闪；须发起技能与判定结果，确认是否继续求实体闪。 |
| vine | [藤甲](../../../cards/normal/jun/TengJia.as) / [TengJia](../../../cards/skill/jun/TengJia.as) | 136, 149 | 普通杀、南蛮、万箭免疫，火伤加一；分别在杀、锦囊及伤害处理。 |
| silver_lion | [白银狮子](../../../cards/normal/jun/BaiYinShiZi.as) / [BaiYinShiZi](../../../cards/skill/jun/BaiYinShiZi.as) | 148 | 每次伤害至多一点，离开装备区时回复；同一次替换装备可能连续改变牌区和 HP。 |
| renwang_shield | [仁王盾](../../../cards/normal/ex/RenWangDun.as) / [RenWangDun](../../../cards/skill/ex/RenWangDun.as) | 107 | 黑杀无效，须采用视为杀的实际颜色；无视防具时不生效。 |
| jueying | [绝影](../../../cards/normal/JueYing.as) / [JueYing](../../../cards/skill/JueYing.as) | 83 | 防御马，其他人至装备者距离加一，和其他防御马共用槽。 |
| dilu | [的卢](../../../cards/normal/DiLu.as) / [DiLu](../../../cards/skill/DiLu.as) | 70 | 防御马，其他人至装备者距离加一，替换旧马触发失装。 |
| zhuahuangfeidian | [爪黄飞电](../../../cards/normal/ZhuaHuangFeiDian.as) / [ZhuaHuangFeiDian](../../../cards/skill/ZhuaHuangFeiDian.as) | 52 | 防御马，其他人至装备者距离加一，客户端区分具体马牌。 |
| hualiu | [骅骝](../../../cards/normal/jun/HuaLiu.as) / [HuaLiu](../../../cards/skill/jun/HuaLiu.as) | 134 | 军争防御马，其他人至装备者距离加一。 |
| chitu | [赤兔](../../../cards/normal/ChiTu.as) / [ChiTu](../../../cards/skill/ChiTu.as) | 31 | 进攻马，装备者至其他人距离减一，作成本时需重新计距离。 |
| dayuan | [大宛](../../../cards/normal/DaWan.as) / [DaWan](../../../cards/skill/DaWan.as) | 104 | 进攻马，装备者至其他人距离减一，和其他进攻马共用槽。 |
| zixing | [紫骍](../../../cards/normal/ZiXing.as) / [ZiXing](../../../cards/skill/ZiXing.as) | 13 | 进攻马，装备者至其他人距离减一。 |

## 武将与技能

各包以 Python 的注册表为索引。武将链接为 AS3 构造函数，技能链接为具体 AS3 技能类，括号数字为客户端 SpellID。仅有部分技能对应时仍逐个列出服务端技能。两种素将仅列近似角色。军争身份场可发到的缺将也会影响左慈等技能的候选。

### standard

[Python 规则文件](../generals/standard.py)

| 服务端将 | 客户端角色 | 初始技能对应 | 对接判断与具体交互 |
|---|---|---|---|
| caocao | [曹操](../../../cards/general/CaoCao.as) 15 | jianxiong → [奸雄](../../../cards/skill/JianXiong.as) (42)、hujia → [护驾](../../../cards/skill/HuJia.as) (43) | 护驾逐座委托，须同时表达求闪者、代出者及技能。奸雄只取仍在桌面的实体，借刀杀、青龙追杀的 respond 已清走成本。 |
| simayi | [司马懿](../../../cards/general/SiMaYi.as) 16 | fankui → [反馈](../../../cards/skill/FanKui.as) (47)、guicai → [鬼才](../../../cards/skill/GuiCai.as) (48) | 反馈为来源的暗手牌或明装备，鬼才须先显示当前判定牌，替换后显示新结果。 |
| xiahoudun | [夏侯惇](../../../cards/general/XiaHouDun.as) 17 | ganglie → [刚烈](../../../cards/skill/GangLie.as) (49) | 判定非红桃后由伤害来源选弃两手牌或受伤，须将决策权切换给来源。 |
| zhangliao | [张辽](../../../cards/general/ZhangLiao.as) 18 | tuxi → [突袭](../../../cards/skill/TuXi.as) (44) | AS3 选一至两座，Python 可依次选两座后逐人获牌；批量答复需拆开。 |
| xuchu | [许褚](../../../cards/general/XuChu.as) 19 | luoyi → [裸衣](../../../cards/skill/LuoYi.as) (50) | 摸牌数量与本回合杀、决斗的加伤状态一起同步。 |
| guojia | [郭嘉](../../../cards/general/GuoJia.as) 20 | tiandu → [天妒](../../../cards/skill/TianDu.as) (51)、yiji → [遗计](../../../cards/skill/YiJi.as) (52) | 遗计存在输入缺口。AS3 用 LastWarchCardIDs 选择一或两张并指定他人；Python 按固定顺序只问接收座（含自己），未把两张私览牌及当前牌交给 controller。天妒有独立取得判定牌分支。 |
| zhenji | [甄姬](../../../cards/general/ZhenJi.as) 21 | luoshen → [洛神](../../../cards/skill/LuoShen.as) (45)、qingguo → [倾国](../../../cards/skill/QingGuo.as) (46) | 洛神反复询问及判定，倾国走黑色手牌转闪。 |
| liubei | [刘备](../../../cards/general/LiuBei.as) 1 | rende → [仁德](../../../cards/skill/RenDe.as) (31)、jijiang → [激将](../../../cards/skill/JiJiang.as) (32) | 仁德先选目标再逐张给牌，累计送出两张回血；激将代杀需显示供牌者。 |
| guanyu | [关羽](../../../cards/general/GuanYu.as) 2 | wusheng → [武圣](../../../cards/skill/WuSheng.as) (33) | 红手牌或装备转杀；装备作成本会影响次数或距离。 |
| zhangfei | [张飞](../../../cards/general/ZhangFei.as) 3 | paoxiao → [咆哮](../../../cards/skill/PaoXiao.as) (34) | 出杀次数由本地技能影响；Python legal_actions 也解除该限制。 |
| zhugeliang | [诸葛亮](../../../cards/general/ZhuGeLiang.as) 4 | guanxing → [观星](../../../cards/skill/GuanXing.as) (35)、kongcheng → [空城](../../../cards/skill/KongCheng.as) (36) | 观星窗口一次返回牌序，peek 逐张询问堆顶、堆底。空城在选目标时就生效。 |
| zhaoyun | [赵云](../../../cards/general/ZhaoYun.as) 5 | longdan → [龙胆](../../../cards/skill/LongDan.as) (37) | 杀、闪双向转换，攻守两种操作须显式保留原牌。 |
| machao | [马超](../../../cards/general/MaChao.as) 6 | tieji → [铁骑](../../../cards/skill/TieJi.as) (38)、mashu → [马术](../../../cards/skill/MaShu.as) (70) | 马术影响选座距离，铁骑的判定会直接跳过对应目标的求闪。 |
| huangyueying | [黄月英](../../../cards/general/HuangYueYing.as) 7 | jizhi → [集智](../../../cards/skill/JiZhi.as) (39)、qicai → [奇才](../../../cards/skill/QiCai.as) (40) | 集智有询问和摸牌，奇才解除锦囊距离约束；技能和牌区通知均有需求。 |
| sunquan | [孙权](../../../cards/general/SunQuan.as) 8 | zhiheng → [制衡](../../../cards/skill/ZhiHeng.as) (53)、jiuyuan → [救援](../../../cards/skill/JiuYuan.as) (54) | 制衡丢弃多牌再摸等量牌；吴将救主公的桃由 check_hp 加算。 |
| ganning | [甘宁](../../../cards/general/GanNing.as) 9 | qixi → [奇袭](../../../cards/skill/QiXi.as) (57) | 黑手牌或装备视为过河拆桥；AS3 的牌与目标均有专用选择器。 |
| lumeng | [吕蒙](../../../cards/general/LvMeng.as) 10 | keji → [克己](../../../cards/skill/KeJi.as) (63) | AS3 文案限定出牌阶段，Python 对当前回合响应杀也累计 attacked，克己阶段判定须核对。 |
| huanggai | [黄盖](../../../cards/general/HuangGai.as) 11 | kurou → [苦肉](../../../cards/skill/KuRou.as) (62) | 失去体力会先经历濒死，存活后才摸两张，客户端需按序显示。 |
| zhouyu | [周瑜](../../../cards/general/ZhouYu.as) 12 | yingzi → [英姿](../../../cards/skill/YingZi.as) (55)、fanjian → [反间](../../../cards/skill/FanJian.as) (56) | 英姿增加摸牌；反间先报花色，再随机移交并展示手牌。 |
| daqiao | [大乔](../../../cards/general/DaQiao.as) 13 | guose → [国色](../../../cards/skill/GuoShe.as) (60)、liuli → [流离](../../../cards/skill/LiuLi.as) (61) | 流离有确定差异。AS3 根据选中装备重算距离，Python 先按现装备选目标，再任弃一牌，不会按所弃武器或马重验。 |
| luxun | [陆逊](../../../cards/general/LuXun.as) 14 | qianxun → [谦逊](../../../cards/skill/QianXun.as) (58)、lianying → [连营](../../../cards/skill/LianYing.as) (59) | 谦逊在目标过滤时处理；连营在失去最后手牌的瞬间可询问。 |
| sunshangxiang | [孙尚香](../../../cards/general/SunShangXiang.as) 25 | chujia（缺入口）、jieyin → [结姻](../../../cards/skill/JieYin.as) (69)、xiaoji → [枭姬](../../../cards/skill/XiaoJi.as) (41) | 结姻、枭姬有对应；出嫁在 initial 能换到蜀孙尚香，普通孙尚香缺少该发起技能。 |
| huatuo | [华佗](../../../cards/general/HuaTuo.as) 22 | qingnang → [青囊](../../../cards/skill/QingNang.as) (65)、jijiu → [急救](../../../cards/skill/JiJiu.as) (64) | 青囊选受伤者并弃手牌；急救只在自己回合外用红牌救人。 |
| lubu | [吕布](../../../cards/general/LvBu.as) 23 | wushuang → [无双](../../../cards/skill/WuShuang.as) (66) | 无双需区分连续两闪和决斗中连续两杀，各次应答都消耗实体。 |
| diaochan | [貂蝉](../../../cards/general/DiaoChan.as) 24 | lijian → [离间](../../../cards/skill/LiJian.as) (68)、biyue → [闭月](../../../cards/skill/BiYue.as) (67)、tuoqiao（缺入口） | 离间、闭月有对应；tuoqiao 的主动换装无对应按钮。 |
| zhibasunquan（隐藏） | 制霸孙权，无独立定义 | zhiba（缺入口）、jiuyuan（其他将已有） | 缺独立将；此 zhiba 是按损血量增加制衡次数，不能映射孙策拼点的制霸。 |
| wuxingzhuge（隐藏） | 五星诸葛，无独立定义 | superguanxing（缺入口）、kongcheng（其他将已有） | 缺独立将；superguanxing 固定看五张，在存活少于五人时与普通观星不同。 |
| sujiang（隐藏） | 近似 [ShiBingMan](../../../cards/general/shibing/ShiBingMan.as)（多个士兵 ID） | 无 | 只有近似士兵。神势力、基础五血、无技能，现成士兵配置四血且固定势力。 |
| sujiangf（隐藏） | 近似 [ShiBingWoman](../../../cards/general/shibing/ShiBingWoman.as)（多个士兵 ID） | 无 | 只有近似女士兵。神势力、基础五血、无技能，现成士兵配置四血且固定势力。 |

### wind

[Python 规则文件](../generals/wind.py)

| 服务端将 | 客户端角色 | 初始技能对应 | 对接判断与具体交互 |
|---|---|---|---|
| xiahouyuan | [夏侯渊](../../../cards/general/feng/XiaHouYuan.as) 28 | shensu → [神速](../../../cards/skill/feng/ShenSu.as) (73) | 神速两种跳阶段、第二种装备成本、虚拟杀的目标与响应须分别下发。 |
| caoren | [曹仁](../../../cards/general/feng/CaoRen.as) 29 | jushou → [据守](../../../cards/skill/feng/JuShou.as) (74) | 回合末询问，摸三张并翻面；下次因翻面跳过行动须同步。 |
| huangzhong | [黄忠](../../../cards/general/feng/HuangZhong.as) 26 | liegong → [烈弓](../../../cards/skill/feng/LieGong.as) (71) | 按目标手牌数、本人 HP 或攻击范围判断，选择发动后不进入闪窗口。 |
| weiyan | [魏延](../../../cards/general/feng/WeiYan.as) 27 | kuanggu → [狂骨](../../../cards/skill/feng/KuangGu.as) (72) | Python dealt 要求受伤者仍存活才回复；客户端技能说明按对距离一以内目标造成的每点伤害处理，击杀边界有差异。 |
| zhangjiao | [张角](../../../cards/general/feng/ZhangJiao.as) 32 | guidao → [鬼道](../../../cards/skill/feng/GuiDao.as) (79)、leiji → [雷击](../../../cards/skill/feng/LeiJi.as) (78)、huangtian → [黄天](../../../cards/skill/feng/HuangTian.as) (80) | 鬼道换黑牌、雷击选判定目标、黄天由其他群将献牌；需向发动者之外的座位开放输入。 |
| zhoutai | [周泰](../../../cards/general/feng/ZhouTai.as) 31 | buqu → [不屈](../../../cards/skill/feng/BuQu.as) (77) | 重复点数、不屈牌堆及回血移除哪张都影响后续可见状态。 |
| xiaoqiao | [小乔](../../../cards/general/feng/XiaoQiao.as) 30 | hongyan → [红颜](../../../cards/skill/feng/HongYan.as) (76)、tianxiang → [天香](../../../cards/skill/feng/TianXiang.as) (75) | 红颜影响有效花色，天香转移来源、属性、伤害量，受伤人再摸牌。 |
| yuji | [于吉](../../../cards/general/feng/YuJi.as) 33 | guhuo → [蛊惑](../../../cards/skill/feng/GuHuo.as) (81) | 须先发送声明与暗置牌，按座质疑，然后按真假结算；质疑前不可广播真实手牌。 |

### fire

[Python 规则文件](../generals/fire.py)

| 服务端将 | 客户端角色 | 初始技能对应 | 对接判断与具体交互 |
|---|---|---|---|
| xunyu | [荀彧](../../../cards/general/huo/XunYu.as) 35 | quhu → [驱虎](../../../cards/skill/huo/QuHu.as) (92)、jieming → [节命](../../../cards/skill/huo/JieMing.as) (93) | 驱虎拼点成功后再选攻击范围内受害者；节命按伤害点数分别补牌。 |
| dianwei | [典韦](../../../cards/general/huo/DianWei.as) 34 | qiangxi → [强袭](../../../cards/skill/huo/QiangXi.as) (91) | 强袭二选一，弃已装备武器要重算攻击范围，否则可选失去体力。 |
| wolong | [卧龙诸葛亮](../../../cards/general/huo/WoLongZhuGeLiang.as) 37 | huoji → [火计](../../../cards/skill/huo/HuoJi.as) (97)、kanpo → [看破](../../../cards/skill/huo/KanPo.as) (98)、bazhen → [八阵](../../../cards/skill/huo/BaZhen.as) (96) | 火计、看破的颜色与使用场景不同；八阵复用无防具时的八卦判定。 |
| pangtong | [庞统](../../../cards/general/huo/PangTong.as) 36 | lianhuan → [连环](../../../cards/skill/huo/LianHuan.as) (94)、niepan → [涅槃](../../../cards/skill/huo/NiePan.as) (95) | 连环与实体铁索共用双目标漏结算；涅槃有清区、翻正、解横置及回复摸牌分支。 |
| taishici | [太史慈](../../../cards/general/huo/TaiShiCi.as) 38 | tianyi → [天义](../../../cards/skill/huo/TianYi.as) (99) | 天义拼点后需同步杀次数、距离、目标上限或禁杀标记。 |
| yuanshao | [袁绍](../../../cards/general/huo/YuanShao.as) 41 | luanji → [乱击](../../../cards/skill/huo/LuanJi.as) (102)、xueyi → [血裔](../../../cards/skill/huo/XueYi.as) (103) | 乱击消耗同花色双手牌；血裔按存活的其他群将数改变手牌上限。 |
| shuangxiong | [颜良&文丑](../../../cards/general/huo/YanLiangWenChou.as) 40 | shuangxiong → [双雄](../../../cards/skill/huo/ShuangXiong.as) (101) | AS3 ShuangXiong.DecideFlower 控制技能能否使用，需同步判定花色；Python turn 存红黑。 |
| pangde | [庞德](../../../cards/general/huo/PangDe.as) 39 | mengjin → [猛进](../../../cards/skill/huo/MengJin.as) (100)、mashu → [马术](../../../cards/skill/MaShu.as) (70) | 马术和猛进都有实现。猛进在杀被闪后选对手手牌或装备弃置。 |

### forest

[Python 规则文件](../generals/forest.py)

| 服务端将 | 客户端角色 | 初始技能对应 | 对接判断与具体交互 |
|---|---|---|---|
| caopi | [曹丕](../../../cards/general/lin/CaoPi.as) 43 | xingshang → [行殇](../../../cards/skill/lin/XingShang.as) (105)、fangzhu → [放逐](../../../cards/skill/lin/FangZhu.as) (106)、songwei → [颂威](../../../cards/skill/lin/SongWei.as) (107) | 行殇移牌、放逐摸牌翻面、颂威由判定角色决定；身份及势力决定可用性。 |
| xuhuang | [徐晃](../../../cards/general/lin/XuHuang.as) 42 | duanliang → [断粮](../../../cards/skill/lin/DuanLiang.as) (104) | 断粮黑基本或装备转兵粮，距离放宽至二；装备作成本的距离需核对。 |
| menghuo | [孟获](../../../cards/general/lin/MengHuo.as) 47 | huoshou → [祸首](../../../cards/skill/lin/HuoShou.as) (115)、zaiqi → [再起](../../../cards/skill/lin/ZaiQi.as) (116) | 祸首分离南蛮使用者与伤害来源；再起逐张揭示并分流红桃与其他牌。 |
| zhurong | [祝融](../../../cards/general/lin/ZhuRong.as) 46 | juxiang → [巨象](../../../cards/skill/lin/JuXiang.as) (113)、lieren → [烈刃](../../../cards/skill/lin/LieRen.as) (114) | 巨象在结算结束后从弃牌堆收实体南蛮，烈刃有拼点与后续取牌。 |
| sunjian | [孙坚](../../../cards/general/lin/SunJian.as) 44 | yinghun → [英魂](../../../cards/skill/lin/YingHun.as) (108) | 按损血数两种摸弃组合，由技能拥有者选分支，再由目标执行。 |
| lusu | [鲁肃](../../../cards/general/lin/LuSu.as) 49 | haoshi → [好施](../../../cards/skill/lin/HaoShi.as) (120)、dimeng → [缔盟](../../../cards/skill/lin/DiMeng.as) (121) | 好施选最少手牌的其他角色；缔盟直接交换 hand 列表，无逐张移动事件。 |
| jiaxu | [贾诩](../../../cards/general/lin/JiaXu.as) 48 | wansha → [完杀](../../../cards/skill/lin/WanSha.as) (117)、weimu → [帷幕](../../../cards/skill/lin/WeiMu.as) (119)、luanwu → [乱武](../../../cards/skill/lin/LuanWu.as) (118) | 帷幕改变黑锦囊目标，完杀限制求桃座位，乱武按最近距离逐人询问。 |
| dongzhuo | [董卓](../../../cards/general/lin/DongZhuo.as) 45 | jiuchi → [酒池](../../../cards/skill/lin/JiuChi.as) (109)、roulin → [肉林](../../../cards/skill/lin/RouLin.as) (110)、benghuai → [崩坏](../../../cards/skill/lin/BengHuai.as) (111)、baonue → [暴虐](../../../cards/skill/lin/BaoNue.as) (112) | 酒池视为酒，肉林改变求闪次数；崩坏永久改上限或失血，暴虐按伤害来源询问判定。 |

### mountain

[Python 规则文件](../generals/mountain.py)

| 服务端将 | 客户端角色 | 初始技能对应 | 对接判断与具体交互 |
|---|---|---|---|
| zhanghe | [张郃](../../../cards/general/shan/ZhangHe.as) 50 | qiaobian → [巧变](../../../cards/skill/shan/QiaoBian.as) (122) | 巧变可跳四个阶段；移牌的 Python 选项含来源、去向、实体及槽位，AS3 有专窗。 |
| dengai | [邓艾](../../../cards/general/shan/DengAi.as) 51 | tuntian → [屯田](../../../cards/skill/shan/TunTian.as) (123)、zaoxian → [凿险](../../../cards/skill/shan/ZaoXian.as) (124) | 屯田有明置田堆、距离变化及判定，凿险觉醒取得急袭（AS3 JiXi 139）。 |
| liushan | [刘禅](../../../cards/general/shan/LiuShan.as) 53 | xiangle → [享乐](../../../cards/skill/shan/XiangLe.as) (127)、fangquan → [放权](../../../cards/skill/shan/FangQuan.as) (128)、ruoyu → [若愚](../../../cards/skill/shan/RuoYu.as) (129) | 放权有额外回合，若愚改变体力上限并取得激将，享乐须向杀的使用者询问成本。 |
| jiangwei | [姜维](../../../cards/general/shan/JiangWei.as) 52 | tiaoxin → [挑衅](../../../cards/skill/shan/TiaoXin.as) (125)、zhiji → [志继](../../../cards/skill/shan/ZhiJi.as) (126) | 志继的先后顺序不同：客户端描述先回复或摸牌再减上限，Python wake 先减上限再检查 lost，可能失去回复选项。 |
| sunce | [孙策](../../../cards/general/shan/SunCe.as) 54 | jiang → [激昂](../../../cards/skill/shan/JiAng.as) (130)、hunzi → [魂姿](../../../cards/skill/shan/HunZi.as) (131)、suncezhiba → [制霸](../../../cards/skill/shan/ZhiBa.as) (132) | 制霸对应 suncezhiba；魂姿取得英姿、英魂后还会影响接受拼点。激昂在使用或成为目标时摸牌。 |
| erzhang | [张昭&张纮](../../../cards/general/shan/ZhangZhaoZhangHong.as) 55 | zhijian → [直谏](../../../cards/skill/shan/ZhiJian.as) (133)、guzheng → [固政](../../../cards/skill/shan/GuZheng.as) (134) | 直谏直接进入空装备槽；固政 Python 在还牌后自动拿走其余，客户端文案允许选择是否取得，须核对可放弃分支。 |
| caiwenji | [蔡文姬](../../../cards/general/shan/CaiWenJi.as) 57 | beige → [悲歌](../../../cards/skill/shan/BeiGe.as) (137)、duanchang → [断肠](../../../cards/skill/shan/DuanChang.as) (138)、guixiang（缺入口） | 悲歌、断肠有对应；guixiang 开局改为魏蔡文姬，山包武将缺少该入口。 |
| zuoci | [左慈](../../../cards/general/shan/ZuoCi.as) 56 | huashen → [化身](../../../cards/skill/shan/HuaShen.as) (135)、xinsheng → [新生](../../../cards/skill/shan/XinSheng.as) (136) | 化身需私发候选将、展示已选形态及技能、动态改势力性别。Python 的候选形态可包含客户端缺将。 |
| zuocif（隐藏） | 女性左慈，无独立定义 | huashen（其他将已有）、xinsheng（其他将已有） | 独立女性左慈无将 ID；借用普通左慈的技能类不能直接表达该起始形态。 |

### god

[Python 规则文件](../generals/god.py)

| 服务端将 | 客户端角色 | 初始技能对应 | 对接判断与具体交互 |
|---|---|---|---|
| shenguanyu | [神关羽](../../../cards/general/feng/GuanYuShen.as) 201 | wushen → [武神](../../../cards/skill/feng/WuShen.as) (301)、wuhun → [武魂](../../../cards/skill/feng/WuHun.as) (302) | 武神强制红桃手牌视杀，武魂需跨座标记、并列选座及死亡判定。 |
| shenlumeng | [神吕蒙](../../../cards/general/feng/LvMengShen.as) 202 | shelie → [涉猎](../../../cards/skill/feng/SheLie.as) (303)、gongxin → [攻心](../../../cards/skill/feng/GongXin.as) (304) | 涉猎 Python 按花色分次选，客户端看五张；攻心必须私览全部手牌，Python 仅把可选红桃作为 options，零红桃会直接跳过 choose。 |
| shenzhouyu | [神周瑜](../../../cards/general/huo/ZhouYuShen.as) 203 | qinyin → [琴音](../../../cards/skill/huo/QinYin.as) (305)、greatyeyan → [业炎](../../../cards/skill/huo/YeYan.as) (306)、mediumyeyan → [业炎](../../../cards/skill/huo/YeYan.as) (306)、smallyeyan → [业炎](../../../cards/skill/huo/YeYan.as) (306) | 三种业炎对应一个 YeYan，按各目标分配点数和四花色成本拆解；琴音另有全场回复或失血选择。 |
| shenzhugeliang | [神诸葛亮](../../../cards/general/huo/ZhuGeLiangShen.as) 204 | qixing → [七星](../../../cards/skill/huo/QiXing.as) (307)、kuangfeng → [狂风](../../../cards/skill/huo/KuangFeng.as) (308)、dawu → [大雾](../../../cards/skill/huo/DaWu.as) (309) | 七星面朝下的私人牌堆和等量交换，狂风、大雾的标记有施加者和到期回合。 |
| shencaocao | [神曹操](../../../cards/general/lin/CaoCaoShen.as) 205 | guixin → [归心](../../../cards/skill/lin/GuiXin.as) (310)、feiying → [飞影](../../../cards/skill/lin/FeiYing.as) (311) | 归心每点伤害可逐人获得区域牌、翻面，飞影改变别人到自己的距离。 |
| shenlubu | [神吕布](../../../cards/general/lin/LvBuShen.as) 206 | kuangbao → [狂暴](../../../cards/skill/lin/KuangBao.as) (312)、wumou → [无谋](../../../cards/skill/lin/WuMou.as) (313)、wuqian → [无前](../../../cards/skill/lin/WuQian.as) (314)、shenfen → [神愤](../../../cards/skill/lin/ShenFen.as) (315) | 暴怒标记、无谋二选一、无前临时无双和无视指定防具、神愤逐批伤害及弃装备手牌均须同步。 |
| shenzhaoyun | 神赵云，无独立定义 | juejing（缺入口）、longhun（缺入口） | 缺对应神将与绝境、龙魂技能入口；普通赵云的龙胆不能表达按体力张数及花色转四类牌。 |
| shensimayi | 神司马懿，无独立定义 | renjie（缺入口）、baiyin（缺入口）、lianpo（缺入口） | 缺对应神将与忍戒、拜印、连破入口；觉醒所得极略还引入多种技能选择。 |

### sp

[Python 规则文件](../generals/sp.py)

| 服务端将 | 客户端角色 | 初始技能对应 | 对接判断与具体交互 |
|---|---|---|---|
| yangxiu | 杨修，无独立定义 | jilei（缺入口）、danlao（缺入口） | 缺对应将与鸡肋、啖酪入口；鸡肋的禁止牌类还影响其他座位本地可选牌。 |
| gongsunzan | [公孙瓒](../../../cards/general/online/GongSunZan.as) 101 | yicong → [义从](../../../cards/skill/online/YiCong.as) (204) | 义从随 HP 跨过 2 的边界切换距离效果，前端需要即时刷新。 |
| yuanshu | [袁术](../../../cards/general/online/YuanShu.as) 100 | yongsi → [庸肆](../../../cards/skill/online/YongSi.as) (202)、weidi → [伪帝](../../../cards/skill/online/WeiDi.as) (203) | 庸肆随存活势力数改变摸弃牌，伪帝在 initial 复制主公技；后续主公觉醒或失技时 Python 未重新计算复制集。 |
| sp_diaochan（隐藏） | [SP貂蝉](../../../cards/general/online/DiaoChanOnline.as) 102 | lijian → [离间](../../../cards/skill/LiJian.as) (68)、biyue → [闭月](../../../cards/skill/BiYue.as) (67)、xuwei（缺入口） | 离间、闭月对应 SP 貂蝉；xuwei 切回普通貂蝉无对应入口。不可误用 ☆SP 貂蝉。 |
| sp_sunshangxiang（隐藏） | [SP孙尚香](../../../cards/general/online/SunShangXiangOnline.as) 103 | jieyin → [结姻](../../../cards/skill/JieYin.as) (69)、xiaoji → [枭姬](../../../cards/skill/XiaoJi.as) (41) | 独立蜀势力角色与结姻、枭姬均有映射；从吴孙尚香切到此形态另有缺口。 |
| shenlvbu1（隐藏） | [神吕布(最强神话)](../../../cards/general/hulaoguan/LvBuShenHua.as) 191 | mashu → [马术](../../../cards/skill/MaShu.as) (70)、wushuang → [无双](../../../cards/skill/WuShuang.as) (66) | 虎牢 8 血第一形态，降至 4 或以下打断当前回合，需切换将与顺序。 |
| shenlvbu2（隐藏） | [神吕布(暴怒的战神)](../../../cards/general/hulaoguan/LvBuZhanShen.as) 192 | mashu → [马术](../../../cards/skill/MaShu.as) (70)、wushuang → [无双](../../../cards/skill/WuShuang.as) (66)、xiuluo → [修罗](../../../cards/skill/hulaoguan/XiuLuo.as) (351)、shenwei → [神威](../../../cards/skill/hulaoguan/ShenWei.as) (352)、shenji → [神戟](../../../cards/skill/hulaoguan/ShenJi.as) (353) | 虎牢 4 血第二形态；修罗须配对手牌和判定区同花色牌，神威和神戟改变摸牌、上限和杀目标数。 |
| sp_guanyu | SP 关羽，无独立定义 | wusheng（其他将已有）、danji（缺入口） | 缺魏关羽与单骑觉醒入口；普通或神关羽的身份、技能组合不同。 |
| sp_caiwenji（隐藏） | [SP蔡文姬](../../../cards/general/online/CaiWenJiOnline.as) 112 | beige → [悲歌](../../../cards/skill/shan/BeiGe.as) (137)、duanchang → [断肠](../../../cards/skill/shan/DuanChang.as) (138) | 独立魏蔡文姬对应悲歌、断肠；从群形态发动归降类转换的入口另计。 |
| sp_machao（隐藏） | [SP马超](../../../cards/general/online/MaChaoOnline.as) 107 | mashu → [马术](../../../cards/skill/MaShu.as) (70)、tieji → [铁骑](../../../cards/skill/TieJi.as) (38) | 独立群马超有马术、铁骑定义，按对应势力和将 ID 选用。 |

### yjcm

[Python 规则文件](../generals/yjcm.py)

| 服务端将 | 客户端角色 | 初始技能对应 | 对接判断与具体交互 |
|---|---|---|---|
| caozhi | [曹植](../../../cards/general/yijiangchengming/CaoZhi.as) 151 | luoying → [落英](../../../cards/skill/yijiangchengming/LuoYing.as) (401)、jiushi → [酒诗](../../../cards/skill/yijiangchengming/JiuShi.as) (402) | 落英在弃牌及判定弃置时取得梅花，酒诗须保持翻面前后状态。 |
| yujin | [于禁](../../../cards/general/yijiangchengming/YuJin.as) 160 | yizhong → [毅重](../../../cards/skill/yijiangchengming/YiZhong.as) (417) | 毅重的无防具条件与黑杀判断在 slash 中，免伤应向两端显示。 |
| xushu | [徐庶](../../../cards/general/yijiangchengming/XuShu.as) 159 | wuyan → [无言](../../../cards/skill/yijiangchengming/WuYan.as) (415)、jujian → [举荐](../../../cards/skill/yijiangchengming/JuJian.as) (416) | 无言按旧版非延时锦囊失效处理；举荐 AS3 声明 0–3 张，Python 要求至少一张，零张可提交性有待 UI 验证。 |
| masu | [马谡](../../../cards/general/yijiangchengming/MaSu.as) 156 | xinzhan → [心战](../../../cards/skill/yijiangchengming/XinZhan.as) (410)、huilei → [挥泪](../../../cards/skill/yijiangchengming/HuiLei.as) (411) | 心战要私看三张、公开取得红桃、其余指定回堆顺序；挥泪弃掉击杀者手牌和装备。 |
| fazheng | [法正](../../../cards/general/yijiangchengming/FaZheng.as) 154 | enyuan → [恩怨](../../../cards/skill/yijiangchengming/EnYuan.as) (407)、xuanhuo → [眩惑](../../../cards/skill/yijiangchengming/XuanHuo.as) (408) | 恩怨在回血与受伤时走不同分支；眩惑有赠牌、取回、再转给第三座的输入。 |
| lingtong | [凌统](../../../cards/general/yijiangchengming/LingTong.as) 155 | xuanfeng → [旋风](../../../cards/skill/yijiangchengming/XuanFeng.as) (409) | 确定的版本差异。AS3 旋风选有手牌或装备的角色，拆至多两人共两牌；Python 仅在失装时询问，效果是伤害或虚拟杀，且没有弃牌阶段弃两牌的触发。 |
| xusheng | [徐盛](../../../cards/general/yijiangchengming/XuSheng.as) 158 | pojun → [破军](../../../cards/skill/yijiangchengming/PoJun.as) (414) | 破军按受伤者当前 HP 摸至多五张并翻面；应在伤害后更新 UI。 |
| wuguotai | [吴国太](../../../cards/general/yijiangchengming/WuGuoTai.as) 157 | ganlu → [甘露](../../../cards/skill/yijiangchengming/GanLu.as) (412)、buyi → [补益](../../../cards/skill/yijiangchengming/BuYi.as) (413) | 甘露交换整套装备，补益需展示濒死者的牌并按牌类处理。 |
| chengong | [陈宫](../../../cards/general/yijiangchengming/ChenGong.as) 153 | zhichi → [智迟](../../../cards/skill/yijiangchengming/ZhiChi.as) (406)、mingce → [明策](../../../cards/skill/yijiangchengming/MingCe.as) (405) | 明策包括赠牌、指定杀目标及受赠者决策；智迟按当前回合保留免疫。 |
| gaoshun | [高顺](../../../cards/general/yijiangchengming/GaoShun.as) 152 | xianzhen → [陷阵](../../../cards/skill/yijiangchengming/XianZhen.as) (403)、jiejiu → [禁酒](../../../cards/skill/yijiangchengming/JinJiu.as) (404) | 陷阵拼点后对特定座无视距离防具或禁杀，jiejiu 对应客户端 JinJiu（禁酒）。 |

## 判定依据和验证边界

- 双目标铁索做了最小运行验证。清空技能及响应牌，两个目标初始都未横置，从 legal_actions 取得带有这两名目标的 iron_chain，调用 play_action 后两人的 chained 分别为 True、False。原因是 tricks.use 在非全局牌分支使用 a.targets[:1]。AS3 TieSuoLianHuan 明确设 targetCountMax = 2。庞统以梅花手牌转换时进入同一分支。
- 旋风同时查了客户端技能配置、XuanFeng.Use、XuanFengTargetSelector.IsAllowSeat 和桌面拆牌处理。服务端 yjcm.event 的对应分支只监听装备 lost，目标可选任一其他角色，随后调用 damage 或 slash。即使牌和技能 ID 全部正确，双方给玩家的选择及结果也不同。
- 对应某个武将和技能 ID，只能证明客户端能实例化该交互；触发时点、嵌套结算、应答取消、牌可见性及服务端回包仍需联调。实例覆盖了静态注册全集，运行验证限于铁索定向案例及仓库现有测试。
- 实际运行 python -m unittest chibi.test_rules test_lobby -q，共 13 项通过，包含三个模式中固定种子的 AI 完局及牌守恒。未运行 Flash/Python 端到端对局。
