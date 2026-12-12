"""Probe original Lua 5.1 callbacks against the Python port. See REPORT.md."""
import argparse
import re
from pathlib import Path

from lupa.lua51 import LuaRuntime
from chibi.ai import SmartAI
from chibi.cards import deck
from chibi.engine import Game, MODES
from chibi.model import Action


def read(root, name):
    return (root / name).read_text(encoding="utf-8-sig")


def source_block(source, pattern):
    match = re.search("^" + pattern, source, re.M)
    if not match:
        raise ValueError(f"Lua declaration missing: {pattern}")
    end = re.search(r"^end\s*(?:--[^\n]*)?$", source[match.start():], re.M)
    if not end:
        raise ValueError(pattern)
    return source[match.start():match.start() + end.end()]


def make_lua(root):
    lua = LuaRuntime()
    lua.execute("""
        SmartAI = {}
        sgs = {ai_skill_invoke={}, ai_assumed={}, ai_royalty={}, ai_explicit={},
               QList2Table=function(xs) return xs end, qlist=ipairs}
        function speakTrigger() end
        function player(name, role)
            return {
                objectName=function() return name end,
                getRole=function() return role end,
                isLord=function() return role=="lord" end,
                hasSkill=function(self,s) return self.skills[s] end,
                getKingdom=function(self) return self.kingdom end,
                isKongcheng=function(self) return #self.cards==0 end,
                getHandcards=function(self) return self.cards end,
                getLostHp=function(self) return self.maxhp-self.hp end,
                getHp=function(self) return self.hp end,
                faceUp=function(self) return self.up end,
                getWeapon=function(self) return self.weapon end,
                skills={}, cards={}, up=true, kingdom="wei", hp=4, maxhp=4
            }
        end
        function card(name)
            return {objectName=function() return name end,
                    inherits=function(self,k) return name==k end}
        end
    """)
    smart = read(root, "lua/ai/smart-ai.lua")
    lua.execute(source_block(smart, r"function SmartAI:filterEvent\("))
    lua.execute(read(root, "lua/ai/intention-ai.lua"))
    lua.execute(read(root, "lua/ai/hulaoguan-ai.lua"))
    for filename, names in [
        ("sp-ai", ["chujia","guixiang"]), ("thicket-ai", ["zaiqi"]),
        ("fire-ai", ["niepan"]), ("yjcm-ai", ["pojun"]),
        ("wind-ai", ["jushou"]), ("god-ai", ["shelie"]), ("mountain-ai", ["tuntian"]),
        ("standard-skill-ai", ["ice_sword"]),
    ]:
        source = read(root, f"lua/ai/{filename}.lua")
        for key in names:
            lhs = rf'sgs\.ai_skill_invoke(?:\.{key}|\["{key}"\])\s*=\s*'
            constant = re.search("^"+lhs+"(true|false)\\b", source, re.M)
            lua.execute(constant.group() if constant else source_block(source,lhs+"function"))
    return lua


def passive(g,p,prompt,opts,optional,ctx):
    return None if optional else opts[0]


def prepare(mode):
    g=Game(mode,seed=0)
    for i in range(g.capacity):
        g.ready(g.join(str(i),passive))
    g.start()
    for p in g.players:
        p.skills.clear()
        g.clear(p,p.area)
        p.hp=p.max_hp=4
    return g


def events(root,lua):
    source=read(root,"src/server/structs.h")
    enum=source.split("enum TriggerEvent{",1)[1].split("NumOfEvents",1)[0]
    names=re.findall(r"\b(\w+)\s*,",enum)
    for i,name in enumerate(names):
        lua.globals().sgs[name]=i
    return names


def trace_filters(lua,names,mode):
    # Recorder and second observer are distinct, as in RoomThread::trigger.
    # Count updatePlayers invocations; its internals require a live engine.
    lua.execute("""
        lord=player("lord","lord"); actor=player("actor","rebel")
        local function observer()
            return setmetatable({room={getCurrent=function() return actor end, output=function() end},
                updates=0, turns=0, isFriend=function() return false end,
                updatePlayers=function(self) self.updates=self.updates+1 end,
                updateRoyalty=function(self,p) self.turns=self.turns+1 end},
                {__index=SmartAI})
        end
        recorder=observer(); second=observer()
        function probe(event,roleCount)
            sgs.recorder=recorder
            recorder.updates=0; second.updates=0; recorder.turns=0
            sgs.ai_explicit={actor="rebelish"}
            sgs.ai_royalty={actor=-70}; sgs.ai_anti_lord={}
            sgs.ai_assumed={rebel=roleCount-1, loyalist=0, renegade=0}
            sgs.ai_renegade_suspect={}; sgs.ai_lord_tolerance={}
            sgs.ai_snat_disma_effect=event==sgs.CardLost
            sgs.ai_snat_dism_from=actor
            local function named(n) return {className=function() return n end} end
            local data={
                toCardUse=function() return {from=actor,to={lord},card=named("Indulgence")} end,
                toCardEffect=function() return {from=actor,to=lord,card=named("Duel")} end,
                toCardMove=function() return {from=lord,from_place=2} end
            }
            recorder:filterEvent(event,actor,data)
            second:filterEvent(event,actor,data)
            return recorder.updates, second.updates, recorder.turns, sgs.ai_royalty.actor,
                   sgs.ai_explicit.actor or "-",sgs.ai_assumed.rebel
        end
    """)
    for name in names:
        out=lua.globals().probe(lua.globals().sgs[name],MODES[mode].count("F"))
        print("filter",mode,name,*out,sep="\t")


# general, prompt, player side, target side, input fixture
CASES = [
    ("shenlvbu1","weapon_recast","lord","other","blade"),
    ("shenlvbu1","weapon_recast","lord","other","armed_crossbow"),
    ("sujiang","weapon_recast","other","lord","armed_blade"),
    ("zhugeliang","draw_1v3","other","lord","empty"),
    ("zhugeliang","draw_1v3","other","lord","hand"),
    ("sunshangxiang","chujia","other","lord","shu"),
    ("sunshangxiang","chujia","other","lord","wei"),
    ("caiwenji","guixiang","other","lord","wei"),
    ("menghuo","zaiqi","other","lord","lost1"),
    ("menghuo","zaiqi","other","lord","lost2"),
    ("pangtong","niepan","other","lord","no_peach"),
    ("pangtong","niepan","other","lord","peach"),
    ("xusheng","pojun","other","lord","enemy4"),
    ("xusheng","pojun","other","lord","enemy1"),
    ("xusheng","pojun","other","lord","enemy_down"),
    ("caoren","jushou","other","lord","ordinary"),
    ("shenlumeng","shelie","other","lord","ordinary"),
    ("dengai","tuntian","other","lord","ordinary"),
    ("sujiang","ice_sword","other","lord","enemy_armor"),
]


def compare_choices(root,lua,mode):
    from chibi.generals import GENERALS, standard, wind
    hulao_pool={r[0] for m in (standard,wind) for r in m.GENERALS} | {"shenlvbu1"}
    for general,prompt,side,_,fixture in CASES:
        exclusive=prompt in ("weapon_recast","draw_1v3")
        if mode!="04_1v3" and exclusive or mode=="04_1v3" and general not in hulao_pool:
            continue
        # Use a normal pool general for the equipment-only identity-game fixture.
        if general=="sujiang" and not exclusive:
            general="guanyu"
        if mode=="04_1v3" and prompt=="chujia":
            continue  # boss kingdom is fixed
        g=prepare(mode)
        p=g.lord if side=="lord" else next(q for q in g.players if q.role=="rebel")
        q=g.lord if p is not g.lord else g.players[1]
        g.set_general(p,general,True)
        if fixture in ("shu","wei"):
            g.lord.kingdom=fixture
        if fixture.startswith("lost"):
            p.hp=p.max_hp-int(fixture[-1])
        if prompt=="niepan":
            p.hp=0
        if fixture=="enemy1":
            q.hp=1
        q.face_up=fixture!="enemy_down"
        all_cards=deck()
        find=lambda name: next(c for c in all_cards if c.name==name)
        if fixture=="peach":
            p.hand.append(find("peach"))
        if fixture=="hand":
            p.hand.append(find("slash"))
        if fixture.startswith("armed"):
            p.equip["weapon"]=find("axe")
        if fixture=="enemy_armor":
            q.equip["armor"]=find("vine")
        chosen=find("crossbow" if fixture=="armed_crossbow" else "blade")
        ctx={"card":chosen} if prompt=="weapon_recast" else {"target":q} if prompt in ("pojun","ice_sword") else {}
        ai=SmartAI()
        py=bool(ai(g,p,prompt,(True,),True,ctx))
        globals_=lua.globals()
        actor=globals_.player("actor",p.role)
        target=globals_.player("target",q.role)
        lord=globals_.player("lord","lord")
        lord.kingdom=g.lord.kingdom
        actor.hp,actor.maxhp=p.hp,p.max_hp
        actor.skills=lua.table_from({s:True for s in p.skills})
        actor.cards=lua.table_from([globals_.card(c.name.capitalize()) for c in p.hand])
        actor.weapon=True if "weapon" in p.equip else None
        target.hp,target.up=q.hp,q.face_up
        globals_.fixture_actor,globals_.fixture_target,globals_.fixture_lord=actor,target,lord
        globals_.fixture_card=globals_.card(chosen.name)
        globals_.armor="armor" in q.equip
        lua.execute("""
            fixture_target.getArmor=function() return armor end
            fixture_target.getHandcardNum=function() return #fixture_target.cards end
            fixture_actor.hasFlag=function() return false end
            self_ai={player=fixture_actor,room={getLord=function() return fixture_lord end},
                     isEnemy=function() return true end,isFriend=function() return false end}
            fixture_data={toCardUse=function() return {card=fixture_card} end,
                          toDying=function() return {who=fixture_actor} end,
                          toSlashEffect=function() return {to=fixture_target} end,
                          toDamage=function() return {to=fixture_target} end}
        """)
        hook=globals_.sgs.ai_skill_invoke[prompt]
        actual=bool(hook(globals_.self_ai,globals_.fixture_data)) if callable(hook) else bool(hook)
        print("choice",mode,general,prompt,fixture,actual,py,"same" if actual==py else "different",sep="\t")


def compare_intentions(lua,mode):
    g=prepare(mode)
    actor=next(p for p in g.players if p.role=="rebel")
    g.current=actor
    lord=g.lord
    c=next(c for c in g.pile if c.name=="indulgence")
    g.pile.remove(c); actor.hand.append(c)
    # Both start from neutral evidence and apply the same rebel -> lord card.
    lua.execute("""
        sgs.ai_royalty={actor=0}; sgs.ai_explicit={}; sgs.ai_anti_lord={}
        sgs.ai_assumed={rebel=1,loyalist=1,renegade=1}
        local data={toCardUse=function() return {from=actor,to={lord},
                    card={className=function() return "Indulgence" end}} end}
        recorder:filterEvent(sgs.CardUsed,actor,data)
    """)
    g.play_action(actor,Action("indulgence",(c,),(lord,)))
    print("intention",mode,"Indulgence",lua.globals().sgs.ai_royalty.actor,
          lua.globals().sgs.ai_explicit.actor,g.intent[actor],sep="\t")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    root=parser.parse_args().source
    lua=make_lua(root)
    names=events(root,lua)
    for mode in MODES:
        trace_filters(lua,names,mode)
        compare_choices(root,lua,mode)
        compare_intentions(lua,mode)


if __name__=="__main__":
    main()
