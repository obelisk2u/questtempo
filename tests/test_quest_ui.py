"""Read the visible card and map in the Lua client, using invented objective rows."""

import unittest

from tests.test_addon import LuaRuntime, load_client


@unittest.skipUnless(LuaRuntime, "Optional dependency: lupa==2.9")
class QuestUI(unittest.TestCase):
    def setUp(self):
        self.lua, self.ns, self.c = load_client()
        self.lua.execute("""
            local c = ...
            function c.words(owner)
                local words = {}
                for _, w in ipairs(c.frames) do
                    if w.parent == owner and w.kind == "text" and w.shown and w.text then
                        words[#words+1] = w.text
                    end
                end
                return table.concat(words, "\\n")
            end
            function c.child(owner, kind)
                for _, w in ipairs(c.frames) do
                    if w.parent == owner and w.kind == kind and w.shown then return w end
                end
            end
        """, self.c)
        self.c.start()
        self.card = self.lua.globals().QuestTempoCard
        self.canvas = self.lua.globals().WorldMapFrame.GetCanvas()

    def test_pickup_card_and_one_click_through_marker(self):
        c, n = self.c, self.ns
        self.assertEqual(c.visiblePins(), 1)
        pin = c.child(self.canvas, "Frame")
        badge = c.child(pin, "Frame")
        self.assertFalse(pin.mouse)
        self.assertFalse(badge.mouse)
        self.assertIsNotNone(c.child(pin, "line"))
        self.assertIsNone(c.child(self.card, "line"))
        self.assertIn("!", c.words(badge))
        for label in (n.current.title, n.current.name):
            self.assertIn(label, c.words(self.card))
            self.assertIn(label, c.words(badge))
        self.assertNotIn(" yd", c.words(self.card))
        for off, on in [("hide", "show"), ("map off", "map focus")]:
            c.command(off)
            self.assertEqual(c.visiblePins(), 0)
            c.command(on)
            self.assertEqual(c.visiblePins(), 1)
        c.combat(True)
        self.assertEqual(c.visiblePins(), 0)
        c.combat(False)
        self.assertEqual(c.visiblePins(), 1)
        c.command("mode quests")
        self.assertEqual(c.visiblePins(), 1)
        c.command("map off")
        c.command("mode full")
        self.assertEqual(c.visiblePins(), 0)
        c.command("map focus")
        c.accept(n.current.quest)
        self.assertEqual(c.visiblePins(), 0)
        c.command("back")
        self.assertEqual(c.visiblePins(), 0)

    def test_zoom_and_edge_placement_reuse_the_marker(self):
        n, c = self.ns, self.c
        pin = c.child(self.canvas, "Frame")
        badge = c.child(pin, "Frame")
        self.assertEqual(pin.scale, .5)
        count = len(c.frames)
        for x, y, side in [(.01, .01, "TOPLEFT"), (.99, .99, "TOPRIGHT")]:
            n.current.x, n.current.y = x, y
            n.updateMap()
            self.assertAlmostEqual(pin.anchor[4], x * 850 * 2)
            self.assertAlmostEqual(pin.anchor[5], -y * 600 * 2)
            self.assertEqual(badge.anchor[1], side)
            top = -pin.anchor[5] - badge.anchor[5]
            self.assertGreaterEqual(top, 0)
            self.assertLessEqual(top + badge.height, 1200)
        self.lua.execute("function WorldMapFrame:GetCanvasScale() return 3 end")
        n.updateMap()
        self.assertAlmostEqual(pin.scale, 1 / 3)
        self.assertAlmostEqual(pin.anchor[4], .99 * 850 * 3)
        self.assertEqual(len(c.frames), count)
        self.lua.execute("function WorldMapFrame:GetMapID() return 999 end")
        n.updateMap()
        self.assertEqual(c.visiblePins(), 0)

    def test_narrow_canvas_leaves_the_center_clear(self):
        self.lua.execute("function WorldMapFrame:GetCanvasScale() return .3 end")
        self.ns.current.x, self.ns.current.y = .50, .45
        self.ns.updateMap()
        pin = self.c.child(self.canvas, "Frame")
        badge = self.c.child(pin, "Frame")
        self.assertEqual(badge.anchor[1], "TOPLEFT")
        self.assertLessEqual(badge.anchor[5], -pin.height / 2)
        left = pin.anchor[4] + badge.anchor[4]
        self.assertGreaterEqual(left, 0)
        self.assertLessEqual(left + badge.width, 850 * .3)

    def test_quest_plan_lists_contacts_and_counters(self):
        self.c.command("plan")
        text = self.c.words(self.ns.plan)
        self.assertIn(self.ns.current.name, text)
        self.assertIn(self.ns.current.title, text)
        self.assertIn("Objectives", text)
        self.assertIn("Turn in", text)
        for other in ("Travel", "Service", "Level up", " yd"):
            self.assertNotIn(other, text)
        self.c.command("plan")
        self.assertFalse(self.ns.plan.shown)

    def test_scroll_viewport_can_reverse_caption_side(self):
        n, c = self.ns, self.c
        n.current.x, n.current.y = .3, .2
        self.lua.execute("""
            local canvas = WorldMapFrame:GetCanvas()
            function canvas:GetEffectiveScale() return 2 end
            function canvas:GetLeft() return -90 end
            function canvas:GetTop() return 500 end
            WorldMapFrame.ScrollContainer = {
                GetEffectiveScale=function() return 1 end,
                GetLeft=function() return 0 end, GetTop=function() return 1000 end,
                GetWidth=function() return 370 end, GetHeight=function() return 300 end
            }
        """)
        n.updateMap()
        pin = c.child(self.canvas, "Frame")
        self.assertEqual(c.child(pin, "Frame").anchor[1], "TOPRIGHT")
        self.lua.execute("function WorldMapFrame.ScrollContainer:GetLeft() return -150 end")
        n.updateMap()
        self.assertEqual(c.visiblePins(), 0)

    def test_interleaved_counters_group_by_quest_in_both_modes(self):
        n, c = self.ns, self.c
        self.lua.execute("""
            local n = ...
            local function task(id, title, index, label, source)
                return {kind="objective", quest=id, title=title, index=index,
                    mapLabel=label, mobName=source, text="Unrelated routing text"}
            end
            local function row(have, need)
                return {numFulfilled=have, numRequired=need, text="Collected "..have.."/"..need}
            end
            n.objectiveGroup = {
                task(81,"Gather supplies",1,"Cloth","Hill weavers"),
                task(82,"West garden",1,"Lilies"),
                task(81,"Gather supplies",2,"Thread"),
                task(81,"Gather supplies",3,"Finished target")
            }
            n.facts[81] = {active=true,objectives={row(3,8),row(1,5),row(2,2)}}
            n.facts[82] = {active=true,objectives={row(7,9)}}
            n.current, n.next, n.note = n.objectiveGroup[1], nil, nil
        """, n)
        for mode in ("quests", "full"):
            c.command("mode " + mode)
            text = c.words(self.card)
            self.assertIn("Any order", text)
            for label in ("Gather supplies", "West garden", "3/8", "1/5", "7/9",
                          "Cloth", "Hill weavers", "Thread", "Lilies"):
                self.assertEqual(text.count(label), 1)
            self.assertLess(text.index("Thread"), text.index("West garden"))
            self.assertNotIn("Finished target", text)
            self.assertNotIn("Unrelated routing text", text)
            self.assertEqual(c.visiblePins(), 0)
        n.facts[81].objectives[2].finished = True
        n.render()
        self.assertNotIn("Thread", c.words(self.card))

    def test_empty_reason_replaces_the_previous_card(self):
        n, c = self.ns, self.c
        first = n.current.title
        n.current = None
        n.emptyReason = "No matching quests are available."
        n.render()
        n.updateMap()
        self.assertIn(n.emptyReason, c.words(self.card))
        self.assertNotIn(first, c.words(self.card))
        self.assertEqual(c.visiblePins(), 0)
