# QSanguosha-Chibi 的 Lua 逐事件对照

在当前 Python 版本上，35 个按模式计数的技能或装备决策样例中，20 个返回相同，15 个返回不同。普通身份局中，双方使用的身份推断状态也不同。样例是有意选择的边界局面，此比例不能推算成整局一致率。

## 范围和复现

源为 `E:\CLionProjects\QSanguosha-Chibi` 当前工作树。比较模式为 `05p`、`04_1v3`、`08p`。标准牌、标准 EX、军争共 160 张、43 个牌名；虎牢关排除两张闪电。武将包含标准、风、火、林、山、神、SP、一将成名。隐藏与变身形态在[武将索引](GENERALS.md)中标记。

原版从 `Engine::createLuaState` 的 SmartAI 加载分支进入 smart-ai.lua，后者按文件尾部的 dofile 顺序载入包策略、intention-ai.lua、通用配置和虎牢关策略。运行的是这个入口的 filterEvent；new-ai.lua 及其 intention-filter.lua 属于另一条脚本路径。武将发动与 AI 决策源可能不同，例如出嫁注册在标准武将中，AI 条件在 sp-ai.lua。服务端在当前事件的触发技能处理后，将该事件递交各 AI；一个技能内部引起的嵌套事件可以先到达 AI。[加载入口](E:/CLionProjects/QSanguosha-Chibi/src/core/engine.cpp:150) · [加载顺序](E:/CLionProjects/QSanguosha-Chibi/lua/ai/smart-ai.lua:3328) · [C++ 分发](E:/CLionProjects/QSanguosha-Chibi/src/server/roomthread.cpp:339) · [SWIG 桥接](E:/CLionProjects/QSanguosha-Chibi/swig/ai.i:198)

从 `_server` 目录运行：

```powershell
uv run --no-project --with lupa python -B -m chibi.audit.compare E:/CLionProjects/QSanguosha-Chibi
python -B -m unittest chibi.test_rules
```

脚本用 Lupa 的 Lua 5.1 解释器直接执行原文件中的函数，使用接口替身代替 Qt/SWIG 的房间、牌和玩家。逐事件探针给两个 Lua AI 实例送入相同事件，令其一为 recorder，统计 updatePlayers、updateRoyalty 调用，并读取真实 refreshRoyalty 的结果。updatePlayers 的内部计算在此探针中由计数器代替。每行事件使用独立初始状态，三模式各输入 37 种枚举；这些输入并非三局真实对局的日志。技能样例执行原 Lua 回调及 Python SmartAI，乐不思蜀样例另走 Python Game.play_action。没有运行原版 Qt 服务端，两端的完整调用顺序尚未做整局双引擎回放。

## 服务端事件

下表每行对应 structs.h 的一个事件，保留源码拼写。加粗的 7 行是 Lua filterEvent 的显式分支。其余 30 行在该函数没有分支，表中定位的是触发技能、询问或规则执行位置。这 30 项仍可能通过 askFor 系列回调使用 Lua。Python 的 Game.emit 按包序遍历；C++ 按触发技能优先级稳定排序并可中断。即使两个位置能对应，也不能据此认定技能先后顺序一致。[枚举](E:/CLionProjects/QSanguosha-Chibi/src/server/structs.h) · [Lua 过滤器](E:/CLionProjects/QSanguosha-Chibi/lua/ai/smart-ai.lua:503) · [Python 分发](E:/AS3Projects/sgs/_server/chibi/engine.py:155)

| 上游事件 | Python 对应位置 | 逐事件结果 |
|---|---|---|
| **GameStart** | [initial](E:/AS3Projects/sgs/_server/chibi/engine.py:153) | 每个 AI 刷新阵营列表。Python 选将、发牌后通知技能；阵营关系在询问时计算。 |
| **TurnStart** | [step](E:/AS3Projects/sgs/_server/chibi/engine.py:579) | 仅 recorder 调用 updateRoyalty(current)；本版本该 Lua 函数体为空。虎牢关的行动编排在 C++ 及 Python 各自的调度器。 |
| **PhaseChange** | [take_turn](E:/AS3Projects/sgs/_server/chibi/engine.py:624) | 每个 AI 在阶段切换刷新阵营。Python 逐六阶段调用技能，inactive 清理和 turn_end 分开，缺少对应的 AI 广播。 |
| DrawNCards | [draw_count](E:/AS3Projects/sgs/_server/chibi/engine.py:637) | Python 用可修改的 amount 处理摸牌数；放弃摸牌的技能另在 phase 分支决策。 |
| HpRecover | [heal](E:/AS3Projects/sgs/_server/chibi/engine.py:296) | Python 先限幅回复再发 healed，回调收到实际回复量。 |
| HpLost | [lose_hp](E:/AS3Projects/sgs/_server/chibi/engine.py:357) | 直接减体力后检查濒死，没有独立的 AI 观察入口。 |
| HpChanged | [check_hp](E:/AS3Projects/sgs/_server/chibi/engine.py:361) | 吕布降到阈值时变身并中断当前结算；其他体力变化未统一广播。 |
| StartJudge | [judge](E:/AS3Projects/sgs/_server/chibi/engine.py:268) | 翻开牌并进入改判循环；没有开始判定的独立通知。 |
| AskForRetrial | [judge](E:/AS3Projects/sgs/_server/chibi/engine.py:268) | Python 以技能、可选牌和 good 谓词询问；Lua 还用 needRetrial、getRetrialCardId 估算。 |
| FinishJudge | [judged](E:/AS3Projects/sgs/_server/chibi/engine.py:293) | Python 移交或弃置判定牌后通知技能，洛英、颂威等可在此响应。 |
| Pindian | [pindian](E:/AS3Projects/sgs/_server/chibi/engine.py:508) | 双方选择牌后按点数比较；Python 返回布尔值，未提供原事件的可观察结构。 |
| Predamage | [damage](E:/AS3Projects/sgs/_server/chibi/engine.py:302) | 原版伤害来源侧的事件只对非传导伤害触发。Python 进入受伤者的 before_damage 并携带来源和传导标记。 |
| Predamaged | [before_damage](E:/AS3Projects/sgs/_server/chibi/engine.py:307) | 受伤者可在此转移伤害；Python 以 cancel 短路，装备修正在其后。 |
| DamageDone | [damage_done](E:/AS3Projects/sgs/_server/chibi/engine.py:331) | Python 携带最终伤害量，通知技能后扣血、检查濒死。 |
| Damage | [dealt](E:/AS3Projects/sgs/_server/chibi/engine.py:338) | 伤害来源侧触发，如破军、烈刃；破军的 AI 询问有实测差异。 |
| Damaged | [damaged](E:/AS3Projects/sgs/_server/chibi/engine.py:349) | 存活受伤者的反馈、遗计、归心等在此处理。 |
| DamageComplete | [damage](E:/AS3Projects/sgs/_server/chibi/engine.py:302) | Python 在伤后处理结束后解链、传导；没有单独供观察的完成回调。 |
| Dying | [dying](E:/AS3Projects/sgs/_server/chibi/engine.py:371) | Niepan 在求桃前询问。手中有足够桃时，两端的 AI 选择不同。 |
| AskForPeaches | [check_hp](E:/AS3Projects/sgs/_server/chibi/engine.py:361) | 按座次和完杀限制逐人响应；Python 以通用 response 询问，Lua 有 askForSinglePeach。 |
| AskForPeachesDone | [check_hp](E:/AS3Projects/sgs/_server/chibi/engine.py:361) | 求桃循环结束后检查体力并决定死亡；没有独立询问完成事件。 |
| **Death** | [death](E:/AS3Projects/sgs/_server/chibi/engine.py:416) | 所有 Lua AI 刷新阵营，recorder 清除死者 explicit、校正 assumed。Python 从存活列表即时推断，缺少同样的计数修正。 |
| GameOverJudge | [kill](E:/AS3Projects/sgs/_server/chibi/engine.py:401) | 先判断胜者再走未终局的 death 技能。结束的对局在两端都可能截断后续事件。 |
| SlashEffect | [basic.slash](E:/AS3Projects/sgs/_server/chibi/cards/basic.py:23) | Python 的目标合法性、流离、目标技能在同一个函数执行。 |
| SlashEffected | [basic.slash](E:/AS3Projects/sgs/_server/chibi/cards/basic.py:23) | 目标防具、毅重、智迟等分支决定杀是否继续。 |
| SlashProceed | [basic.slash](E:/AS3Projects/sgs/_server/chibi/cards/basic.py:23) | 检查铁骑、烈弓及响应张数，再调用 respond；多个原时点合并在一个调用栈里。 |
| SlashHit | [basic.slash](E:/AS3Projects/sgs/_server/chibi/cards/basic.py:23) | 执行寒冰剑、麒麟弓及伤害分支。 |
| SlashMissed | [basic.slash](E:/AS3Projects/sgs/_server/chibi/cards/basic.py:23) | 成功闪避后处理猛进、贯石斧、青龙偃月刀等后续选择。 |
| CardAsked | [respond](E:/AS3Projects/sgs/_server/chibi/engine.py:440) | 护驾、激将、八卦阵、视为牌各有分支；Lua 的 askForCard 还能读取询问模式和原始提示。 |
| **CardUsed** | [used](E:/AS3Projects/sgs/_server/chibi/engine.py:557) | Lua 每个 AI 刷新阵营，recorder 对每个显式目标调用 ai_carduse_intention。Python 在普通牌结算前仅对选定牌名 observe；@技能在更早的分支直接返回。 |
| CardResponsed | [responded](E:/AS3Projects/sgs/_server/chibi/engine.py:478) | 保留原枚举拼写；Python 响应后通知集智、雷击等技能。 |
| CardDiscarded | [drop](E:/AS3Projects/sgs/_server/chibi/engine.py:205) | Python 通常是逐张移动，弃牌阶段末另发 discarded 列表。弃牌动作与弃牌阶段统计不能互换。 |
| **CardLost** | [lost](E:/AS3Projects/sgs/_server/chibi/engine.py:203) | Lua 在拆顺待定时检查 from_place；判定区（枚举值 2）会反转倾向。Python 传 zone 给技能，AI 没有在实际丢牌时修正。 |
| CardLostDone | [move](E:/AS3Projects/sgs/_server/chibi/engine.py:187) | 原版可在一批牌移动结束后通知。Python move 逐张 emit，没有通用批次完成边界。 |
| **CardEffect** | [targeted](E:/AS3Projects/sgs/_server/chibi/cards/tricks.py:25) | 有来源时 C++ 先在来源上触发。Lua 在这个时点按实际目标计算 intention。Python 在杀与锦囊的目标侧触发 targeted，另以出牌时的目标估算倾向。 |
| CardEffected | [tricks.use](E:/AS3Projects/sgs/_server/chibi/cards/tricks.py:25) | 目标能在此取消牌效；Python 用目标技能、无懈链和牌专属判断完成。 |
| CardFinished | [finished_card](E:/AS3Projects/sgs/_server/chibi/engine.py:566) | 普通牌结算后通知巨象等技能；@技能及中断路径可提前返回。 |
| ChoiceMade | [choose](E:/AS3Projects/sgs/_server/chibi/engine.py:69) | Python 校验选择并返回，没有统一的决策事件广播。当前加载的 filterEvent 对此事件无分支。 |

## 牌的身份意图与询问

五人局与八人单内奸局使用相同事件过滤器。虎牢关公开阵营并追加两个模式询问。以初始倾向为零的反贼向主公使用乐不思蜀为例，三种模式的探针均得到 Lua 倾向 -160、标签 rebel，Python 得到 -2。两端数值尺度本来就不同；影响后续选择的差别是 Lua 还维护 explicit、assumed、反主次数、反转证据和内奸嫌疑，Python 只有较小区间的数值。虎牢关 Python 直接按公开阵营判断敌友，因此这项数值差异在虎牢关的作用与身份局不同。[Lua 更新](E:/CLionProjects/QSanguosha-Chibi/lua/ai/intention-ai.lua:309) · [Python 更新](E:/AS3Projects/sgs/_server/chibi/ai.py:14)

| 范围内的牌 | Lua 观察时点或决策 | Python 对照 |
|---|---|---|
| 杀、火杀、雷杀 | CardEffect。检查同阵营、流离、借刀、雷击、遗计；两种属性杀复用杀的意图函数 | 普通出牌时按原目标统一 observe。重定向后的目标、被迫出杀及通过技能发起的杀不会自动得到相同的观察记录 |
| 桃、酒、闪 | 桃有 CardEffect 意图；求桃和普通响应分别询问。酒、闪也参与自救和响应估值 | Python 在救活过程累计帮助倾向，普通响应使用统一的牌代价比较 |
| 乐不思蜀、兵粮寸断、闪电 | 前两种在 CardUsed 按 120 的基础意图计算；闪电走专属 useCardLightning 和判定逻辑 | 前两种统一记敌意；闪电的 Python 出牌分数为定值 |
| 顺手牵羊、过河拆桥 | CardEffect 先检查目标的延时牌，必要时延迟到 CardLost 再判断取自哪个区域 | 出牌就记敌意，帮主公拆乐也可能给出相反的身份信号 |
| 决斗、借刀杀人、火攻、铁索连环 | 各有 CardEffect 处理；离间决斗、借刀标志及目标原来的连环状态影响意图 | 决斗、火攻进入普通 observe；借刀与铁索有规则结算，但缺少相应的意图更新 |
| 南蛮入侵、万箭齐发、五谷丰登 | 注册了 CardEffect 意图函数，当前实现返回 0；出牌和响应仍有对应策略 | Python 评估群体收益，三者也不直接累计敌意；零意图不代表双方会选同一时机使用 |
| 桃园结义、无中生有、无懈可击 | useCardGodSalvation、useCardExNihilo、askForNullification 分别处理。无懈询问带锦囊名、来源、目标及正反方向 | Python 逐目标处理无懈，但给 AI 的提示主要是收益方向和目标，丢失锦囊名与来源上下文 |
| 武器 11 种、防具 4 种、坐骑 7 种 | useEquipCard、evaluateEquip 及各个响应回调；标准 EX 的寒冰剑有专用选择；军争的藤甲等影响目标估值 | AI.score 对安装和替换使用统一槽位规则；装备触发另行询问。已对寒冰剑与虎牢关武器重铸取样 |

上表合计 43 个牌名。完整实体牌按花色、点数见 [decks.py](E:/AS3Projects/sgs/_server/chibi/cards/decks.py)。Lua 的目标选择、牌效意图与 Python 对应入口见 [smart-ai.lua](E:/CLionProjects/QSanguosha-Chibi/lua/ai/smart-ai.lua:818)、[intention-ai.lua](E:/CLionProjects/QSanguosha-Chibi/lua/ai/intention-ai.lua:44)、[ai.py](E:/AS3Projects/sgs/_server/chibi/ai.py)、[tricks.py](E:/AS3Projects/sgs/_server/chibi/cards/tricks.py)。

## 武将与技能询问

在八包内，技能牌也会引发 CardUsed 或 CardEffect。例如仁德在 CardUsed 按给予行为更新倾向，突袭在 CardEffect 更新倾向；举荐、青囊在两处各有注册。Python 通过以 @ 开头的 Action 直接调用包内 activate 并返回，跳过普通牌的 used/finished_card 观察路径。对应的给牌、摸牌或回复效果可以执行，而旁观 AI 学到的身份信息不同。每名武将的技能和源码索引见 [GENERALS.md](GENERALS.md)。[技能牌意图](E:/CLionProjects/QSanguosha-Chibi/lua/ai/intention-ai.lua:150) · [Python 分流](E:/AS3Projects/sgs/_server/chibi/engine.py:518)

| 询问 | 上游决策依据 | Python 对照 |
|---|---|---|
| 发动技能 | askForSkillInvoke 先查布尔值或函数，再查技能频率是否 Frequent | 通用布尔询问多数默认接受；出嫁和归降有固定拒绝分支 |
| 选择目标、选择一项 | askForPlayerChosen、askForChoice 按 reason / skill 分派 | 多数按敌友分数或首项；技能规则中另有合法性过滤 |
| 打出牌、主动出牌 | askForCard、askForUseCard、activate 及各包 getTurnUseCard、ai_skill_use_func | forms 和 legal_actions 枚举合法选择，score 与保留值共同决定实际动作 |
| 拿牌、展示、弃牌 | askForAG、askForCardChosen、askForCardShow、askForDiscard 分别按情境决策 | 多数走统一 choose，按牌型保留值排序，隐藏手牌另行随机抽取 |
| 改判、观星、遗计 | 改判考虑目标、当前结果和保留牌；观星有专用上下排序；遗计判断给谁及给哪张 | judge 的好坏谓词、peek 与目标回调可表达规则，AI 决策信息和算法有所简化 |
| 濒死、无懈 | 独立询问读取濒死对象或锦囊双方和反制层数方向 | 在 respond 中使用相同的候选牌比较，不同提示和上下文决定是否放弃 |

## 实际返回值

下列样例均以同样的生命、手牌、装备、阵营或目标状态执行。五人和八人模式的同一组样例返回值相同，合并显示；计数中分别计算两种模式。敌方指反贼面对主公。模型入口直接调用技能发动回调；“一致”只覆盖表中指定输入。

| 模式 | 武将 / 技能 | 输入 | Lua | Python | 结果 |
|---|---|---|---|---|---|
| 05p、08p | sunshangxiang / chujia | 主公为蜀 | 发动 | 放弃 | 不同 |
| 05p、08p | sunshangxiang / chujia | 主公为魏 | 放弃 | 放弃 | 一致 |
| 05p、08p | caiwenji / guixiang | 主公为魏 | 发动 | 放弃 | 不同 |
| 05p、08p | menghuo / zaiqi | 已损失 1 点体力 | 放弃 | 发动 | 不同 |
| 05p、08p | menghuo / zaiqi | 已损失 2 点体力 | 发动 | 发动 | 一致 |
| 05p、08p | pangtong / niepan | 0 体力，无桃酒 | 发动 | 发动 | 一致 |
| 05p、08p | pangtong / niepan | 0 体力，手中 1 桃 | 放弃 | 发动 | 不同 |
| 05p、08p | xusheng / pojun | 敌方正面、4 体力 | 放弃 | 发动 | 不同 |
| 05p、08p | xusheng / pojun | 敌方正面、1 体力 | 发动 | 发动 | 一致 |
| 05p、08p | xusheng / pojun | 敌方背面、4 体力 | 放弃 | 发动 | 不同 |
| 05p、08p | caoren / jushou | 普通触发询问 | 发动 | 发动 | 一致 |
| 05p、08p | shenlumeng / shelie | 普通触发询问 | 发动 | 发动 | 一致 |
| 05p、08p | dengai / tuntian | 普通触发询问 | 发动 | 发动 | 一致 |
| 05p、08p | guanyu / ice_sword | 敌方有防具、体力大于 1 | 发动 | 发动 | 一致 |
| 04_1v3 | shenlvbu1 / weapon_recast | 无武器，拟使用青龙偃月刀 | 发动 | 放弃 | 不同 |
| 04_1v3 | shenlvbu1 / weapon_recast | 已有武器，拟使用诸葛连弩 | 放弃 | 发动 | 不同 |
| 04_1v3 | sujiang / weapon_recast | 联军已有武器，拟使用青龙偃月刀 | 发动 | 发动 | 一致 |
| 04_1v3 | zhugeliang / draw_1v3 | 空手且有空城 | 放弃 | 发动 | 不同 |
| 04_1v3 | zhugeliang / draw_1v3 | 有手牌且有空城 | 发动 | 发动 | 一致 |
| 04_1v3 | caoren / jushou | 普通触发询问 | 发动 | 发动 | 一致 |
| 04_1v3 | guanyu / ice_sword | 敌方有防具、体力大于 1 | 发动 | 发动 | 一致 |

虎牢关模式脚本按吕布与联军分支处理重铸，还会在空城角色空手时放弃队友阵亡带来的摸牌。[模式策略](E:/CLionProjects/QSanguosha-Chibi/lua/ai/hulaoguan-ai.lua:1)

这些结果定位了 AI 观察边界和决策分歧。完整原版服务端的逐局状态、所有技能交互下的触发优先级、所有 Lua 选择组合尚未被动态验证。复跑时，filter 行依次打印模式、事件、两名观察者的刷新次数、回合钩子次数、倾向、标签、剩余反贼推定数；choice 行依次打印模式、武将、技能、场景及双方返回值；intention 行给出同一张牌对主公使用后的两端身份状态。
