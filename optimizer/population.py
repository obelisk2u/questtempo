"""Time-dependent, finite camp populations shared across all combat decisions."""

from __future__ import annotations

import math
from bisect import bisect_right, insort

DEFAULTS = {
    "populationModel": True,
    "acquireSeconds": 1.25,  # Spot, select and initiate a pull.
    "depletionDistance": 0.55,  # Fractional extra approach at full depletion.
    "addChance": 0.04,  # Baseline chance of extra aggro before risk adjustment.
    "addWork": 0.65,  # Extra fight and recovery fraction if an add interferes.
}


def pool(w, mob, pos):
    """One local population per species and map unless explicitly mapped to a shared one.

    The data do not identify individual spawn points. In particular, observations of
    the same mob from different quest objectives are not separate sources of supply.
    """
    c, m = w.c, w.mobs[mob]
    owner = int(m.get("populationId", mob))
    data = w.mobs[owner]
    density = data.get("density") if data.get("density") is not None else c["density"]
    respawn = data.get("respawn") if data.get("respawn") is not None else c["respawn"]
    size = data.get("population")
    if size is None:
        size = max(1, round(c["nearbySpawns"] * density))
    if density <= 0 or respawn <= 0 or not isinstance(size, int) or size <= 0:
        raise ValueError("Camp density, respawn seconds and spawn count must be positive")
    return (pos[0], owner), size, respawn, density


def label(s):
    """Only live cooldowns can affect a future transition. Relative times suffice."""
    return tuple(
        (key, tuple(t - s.sec for t in ready if t > s.sec))
        for key, ready in sorted(s.population.items())
        if ready and ready[-1] > s.sec
    )


def combat(w, s, mob, n, risk=0, grind=False):
    """Schedule each kill against a physical slot, irrespective of action boundaries."""
    if n <= 0 or s.level >= w.target:
        return
    c, m = w.c, w.mobs[mob]
    key, size, respawn, density = pool(w, mob, s.pos)
    competition = c["competition"]
    if not 0 <= competition < 1:
        raise ValueError("Competition must be below 1 to avoid permanent denial of respawns")
    jitter = c["respawnJitter"]
    expected_return = respawn / (1 - competition)
    acquisition = c.get("acquireSeconds", DEFAULTS["acquireSeconds"])
    extension = c.get("depletionDistance", DEFAULTS["depletionDistance"])
    add_chance = min(1, c.get("addChance", DEFAULTS["addChance"]) * (1 + 0.4 * risk))
    add_work = c.get("addWork", DEFAULTS["addWork"])
    if min(acquisition, extension, add_chance, add_work) < 0:
        raise ValueError("Negative combat time, movement or additional aggro")
    weapon = w.weapons[s.weapon]
    hp_value = m.get("hp") or m.get("health")
    ml = m["level"]
    hp = max(0.5, min(3, hp_value / (28 + 16 * ml + 0.7 * ml**2))) if hp_value else 1
    approach = c["pullYards"] / (c["speed"] * math.sqrt(density))
    if c["chargeSpell"] in s.abilities:
        approach *= 0.8
    per_missing = approach * extension / size
    scale = c["combatScale"] * max(0.9, 1 - 0.035 * (weapon["speed"] - 2.5))
    progression = getattr(w, "progression", None)
    training = (
        w.training_factor(s.abilities)
        if progression
        else max(0.55, 1 - c["abilityBenefit"] * len(s.abilities))
    )
    rush = progression and progression["victoryRush"]
    if rush and rush["spell"] not in s.abilities:
        rush = None
    stance = 0.85 if c["defensiveSpell"] in s.abilities else 1
    pace_by_level = c.get("paceByLevel", {})
    rest_by_level = c.get("restByLevel", {})
    # Work locally, commit an immutable tuple so a shallow copy in State.fork suffices.
    ready = list(s.population.get(key, ()))
    now = s.sec
    rng = s.rng
    roll = rng.random if rng else None
    sink = getattr(w, "camp_sink", None)
    start_time, start_xp, start_pulls = now, s.xp, s.pulls
    waited = searched = moved = aggro = fought = rested = looted = deaths = 0.0
    extra_movement = missed = 0.0
    while n > 0 and s.level < w.target:
        level = s.level
        xp = w.kill_xp(level, ml)
        k = min(n, math.ceil((w.thresholds[level] - s.xp) / xp)) if xp else n
        if s.bandages or s.food:
            k = min(k, s.bandages or s.food)
        if s.wear < c["durabilityPulls"]:
            k = min(k, c["durabilityPulls"] - s.wear)
        delta = max(-5, min(6, ml - level))
        tempo = ((1.3 + 0.54 * level) / weapon["dps"]) ** c["weaponExponent"]
        tempo *= training * max(0.55, 1 + 0.10 * delta + 0.05 * max(0, delta) ** 2)
        defense = 1
        if progression:
            arms, defense = w.arms_factors(level, weapon, s.abilities)
            tempo *= arms
        if s.wear >= c["durabilityPulls"]:
            tempo *= c["repairPenalty"]
        seconds = c["killSeconds"].get(str(mob), (c["baseFight"] + c["fightPerLevel"] * level) * hp)
        fight = seconds * tempo * scale * pace_by_level.get(level, 1)
        exposure = (1 + 0.38 * risk**2) * max(0.4, 1 + 0.6 * delta) * min(3, tempo) * stance
        death = min(0.8, c["deathChance"] * exposure)
        recover = (
            (c["recoveryBase"] + level * c["recoveryPerLevel"])
            * max(0.5, tempo)
            * (1 + 0.12 * risk)
            * defense
            * rest_by_level.get(level, 1)
        )
        post = k - int(s.xp + k * xp >= w.limit)
        if s.bandages:
            s.bandages -= post
            recover *= c["bandageRecovery"]
        elif s.food:
            s.food -= post
            recover *= c["foodRecovery"]
        for j in range(k):
            # An expired slot is available immediately. A dead mob is never ready
            # before its own death time + the sampled respawn interval.
            if len(ready) == size and ready[0] > now:
                waited += ready[0] - now
                now = ready[0]
            if ready and ready[0] <= now:
                del ready[: bisect_right(ready, now)]
            extra = per_missing * len(ready)
            if roll:
                # Symmetric triangular multiplier has mean one and CV 0.25.
                hit = fight * (1 + (roll() + roll() - 1) * math.sqrt(6) / 4)
                scale_move = 0.65 + 0.70 * roll()
                seek = acquisition * (0.75 + 0.5 * roll())
                fraction = add_work if roll() < add_chance else 0
                fatal = int(roll() < min(0.8, death * (1 + fraction)))
                delay = respawn * (1 + jitter * (2 * roll() - 1))
                # A lost tag consumes another independent renewal. Skip long runs
                # of losses analytically for extreme competition profiles.
                if roll() < competition:
                    losses = 1
                    while losses < 32 and roll() < competition:
                        losses += 1
                    if losses == 32:
                        losses += int(math.log1p(-roll()) / math.log(competition))
                    missed += losses
                    delay += respawn * losses
            else:
                hit, scale_move, seek = fight, 1.0, acquisition
                fraction = add_work * add_chance
                fatal = min(0.8, death * (1 + fraction))
                delay = expected_return
                missed += competition / (1 - competition)
            walk = (approach + extra) * scale_move
            add = hit * fraction
            # An opening use needs a previous XP kill, a live window and a ready
            # cooldown. Time spent traveling or waiting can exhaust that window.
            used = rush and s.rush_ready <= now + seek + walk < s.rush_expires
            if used:
                s.rush_ready = now + seek + walk + rush["cooldown"]
            now += seek + walk + hit + add + fatal * c["corpseSeconds"]
            if rush:
                s.rush_expires = now + rush["window"] if xp and fatal < 1 else 0
            fought += hit
            aggro += add
            searched += seek
            moved += walk
            extra_movement += extra * scale_move
            deaths += fatal
            insort(ready, now + delay)
            if j < post:
                rest = recover * (1 + fraction)
                if used:
                    rest *= 1 - c.get("rushBenefit", rush["recoveryReduction"])
                now += rest + c["lootSeconds"]
                rested += rest
                looted += c["lootSeconds"]
        s.sec = now
        s.money += post * round(c["incomeBase"] + c["incomePerLevel"] * level)
        s.pulls += k
        s.wear += k
        if grind:
            s.filler += k
        if progression:
            w.practice(s, weapon, k)
        w.gain(s, k * xp)
        if s.level > level and getattr(w, "boundary", None):
            w.boundary(
                s,
                dict(
                    fighting=fought + aggro,
                    travel=moved,
                    waiting=waited + searched,
                    recovering=rested,
                    loot=looted,
                    corpse=deaths * c["corpseSeconds"],
                ),
                rest if post == k else 0,
                c["lootSeconds"] if post == k else 0,
            )
        if s.marks is not None and s.level > level and post == k and getattr(w, "observer", None):
            # The XP boundary precedes the final recovery and loot in this batch.
            s.marks[s.level] = now - rest - c["lootSeconds"]
        n -= k
    s.deaths += deaths
    s.population[key] = tuple(ready)
    if s.times is not None:
        s.times.update(
            {
                "fighting": fought + aggro,
                "travel": moved,
                "waiting": waited + searched,
                "recovering": rested,
                "loot": looted,
                "corpse": deaths * c["corpseSeconds"],
            }
        )
    if sink is not None:
        sink(
            s,
            mob,
            grind,
            {
                "pulls": s.pulls - start_pulls,
                "xp": s.xp - start_xp,
                "seconds": now - start_time,
                "acquire": searched,
                "movement": moved,
                "depletionMovement": extra_movement,
                "fighting": fought,
                "extraAggro": aggro,
                "recovering": rested,
                "loot": looted,
                "respawnWait": waited,
                "futureLostTags": missed,
                "deaths": deaths,
                "corpse": deaths * c["corpseSeconds"],
            },
        )
