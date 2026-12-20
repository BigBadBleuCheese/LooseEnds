"""
Runs the game's real facial overlay bytecode, from a mood change to the mood handed to the animation state machine,
with and without the sleeping eyes fix.
"""

import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, 'stubs'), os.path.join(HERE, '..', 'src')]

import ea
from codebleu_loose_ends import guard
from codebleu_loose_ends.fixes import sleeping_eyes

OVERLAY = 'animation.animation_overlay'
COMPONENT = 'animation.animation_overlay_component'
BUFFS = 'objects.components.buff_component'


class Asm:
    def __init__(self):
        self.parameters = {}

    def set_parameter(self, name, value):
        self.parameters[name] = value

    def set_actor_parameter(self, actor_name, actor, name, value):
        self.parameters[actor_name, name] = value

    def set_current_state(self, state):
        pass


class Arb:
    pass


class Mood:
    def __init__(self, guid64, asm_param_name):
        self.guid64, self.asm_param_name = guid64, asm_param_name


FINE, SAD, HAPPY = Mood(1, 'Fine'), Mood(2, 'Sad'), Mood(3, 'Happy')
ASLEEP = Mood(sleeping_eyes.MOOD_ASLEEP, None)


class World:
    """A fresh set of EA classes; the overlay element sets the mood twice, as Asm.set_actor and setup_asm_default do."""

    def __init__(self, fixed):
        world = self
        self.played = []
        sleeping_eyes.FIX.state = guard.ACTIVE if fixed else None
        sleeping_eyes.stats['expressions masked'] = 0

        class Sim:
            is_sim = True
            set_mood_asm_parameter = ea.function('sims.sim', 'Sim.set_mood_asm_parameter', {})
            get_mood = ea.function(BUFFS, 'BuffComponent.get_mood', {})
            get_mood_animation_param_name = ea.function(BUFFS, 'BuffComponent.get_mood_animation_param_name', {})

            def __init__(self, *moods, overlay=sleeping_eyes.FACIAL_OVERLAY_MOOD):
                self.sim_info = self
                self.overlays = Component(self, overlay)
                self.feel(*moods)

            def _get_largest_mood(self, predicate=lambda mood: True):
                return next((mood for mood in self.moods if predicate(mood)), FINE), 1, []

            def feel(self, *moods):
                self.moods = moods
                self._active_mood = self._get_largest_mood()[0]
                self.overlays.handle_event(self, None, None)

        class AnimationOverlay:
            update_overlay = ea.function(OVERLAY, 'AnimationOverlay.update_overlay',
                dict(Arb=Arb, distribute_arb_element=lambda arb: world.played.append(arb.mood)))

        class Component:
            handle_event = ea.function(COMPONENT, 'AnimationOverlayComponent.handle_event', {})
            update_animation_overlays = ea.function(COMPONENT, 'AnimationOverlayComponent.update_animation_overlays', {})

            def __init__(self, sim, guid64):
                overlay = AnimationOverlay()
                overlay._sim, overlay._overlay_animation, overlay._overlay_interaction = sim, world.element(guid64), types.SimpleNamespace(sim=sim)
                self.owner, self._animation_overlays = sim, [overlay]

        if fixed:
            AnimationOverlay.update_overlay = sleeping_eyes._make_update_overlay(AnimationOverlay.update_overlay)
            Sim.set_mood_asm_parameter = sleeping_eyes._make_set_mood_asm_parameter(Sim.set_mood_asm_parameter)
        self.Sim = Sim
        self.during_setup = lambda: None
        self.fail = False

    def element(world, element_guid64):
        class Element:
            guid64 = element_guid64

            def __init__(self, interaction, setup_asm_additional, enable_auto_exit):
                self.sim, self.setup_asm_additional = interaction.sim, setup_asm_additional

            def get_asm(self):
                world.during_setup()
                asm = Asm()
                asm.set_parameter('mood', self.sim.get_mood_animation_param_name().lower())
                self.sim.set_mood_asm_parameter(asm, 'x')
                self.setup_asm_additional(asm)
                return asm

            def append_to_arb(self, asm, arb):
                if world.fail:
                    raise RuntimeError('EA failed')
                arb.mood = asm.parameters['mood'], asm.parameters['x', 'mood']
        return Element


def both(mood):
    return mood, mood


class SleepingEyesTests(unittest.TestCase):

    def test_vanilla_shows_a_sleeping_sims_mood(self):
        world = World(fixed=False)
        world.Sim(ASLEEP, SAD)
        self.assertEqual(world.played, [both('sad')])

    def test_fixed_masks_a_sleeping_sims_mood(self):
        for mood in (SAD, HAPPY):
            world = World(fixed=True)
            world.Sim(ASLEEP, mood)
            self.assertEqual(world.played, [both('fine')])
            self.assertEqual(sleeping_eyes.stats['expressions masked'], 1)

    def test_expression_goes_when_falling_asleep_and_returns_on_waking(self):
        world = World(fixed=True)
        sim = world.Sim(SAD)
        sim.feel(ASLEEP, SAD)
        sim.feel(HAPPY, SAD)
        self.assertEqual(world.played, [both('sad'), both('fine'), both('happy')])

    def test_sleep_animations_still_get_the_real_mood(self):
        world = World(fixed=True)
        sim, asm = world.Sim(ASLEEP, SAD), Asm()
        sim.set_mood_asm_parameter(asm, 'x')
        self.assertEqual(asm.parameters, {('x', 'mood'): 'sad'})

    def test_other_overlays_still_get_the_real_mood(self):
        world = World(fixed=True)
        world.Sim(ASLEEP, SAD, overlay=5)
        self.assertEqual(world.played, [both('sad')])

    def test_another_sims_mood_set_during_the_refresh_is_untouched(self):
        world = World(fixed=True)
        other, asm = world.Sim(ASLEEP, HAPPY), Asm()
        world.during_setup = lambda: other.set_mood_asm_parameter(asm, 'y')
        world.Sim(ASLEEP, SAD)
        self.assertEqual(asm.parameters, {('y', 'mood'): 'happy'})
        self.assertEqual(world.played[-1], both('fine'))

    def test_a_failed_refresh_does_not_leak(self):
        world = World(fixed=True)
        sim, asm = world.Sim(SAD), Asm()
        world.fail = True
        with self.assertRaises(RuntimeError):
            sim.feel(ASLEEP, SAD)
        sim.set_mood_asm_parameter(asm, 'x')
        self.assertEqual(asm.parameters, {('x', 'mood'): 'sad'})

    def test_an_error_switches_the_fix_off_and_shows_the_mood_as_the_game_does(self):
        world = World(fixed=True)
        sim = world.Sim(SAD)
        sim.get_mood = lambda: None
        sim.feel(ASLEEP, SAD)
        self.assertEqual(world.played[-1], both('sad'))
        self.assertEqual(sleeping_eyes.FIX.state, guard.FAULTED)

    def test_disabled_fix_passes_through(self):
        world = World(fixed=True)
        sleeping_eyes.FIX.state = guard.DISABLED
        world.Sim(ASLEEP, SAD)
        self.assertEqual(world.played, [both('sad')])


if __name__ == '__main__':
    unittest.main()
