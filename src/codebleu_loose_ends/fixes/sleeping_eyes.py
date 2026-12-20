"""
Sleeping Sims keep their eyes closed instead of showing their mood on their face.

Every Sim has a facial overlay (Facial_Overlay_Mood): a short animation, chosen by mood, that plays over whatever else
the face is doing. Each animation state says whether the overlay may play. The ordinary bed animations turn it off while
the Sim sleeps, but cuddled sleep and sleeping on the ground leave it on, so the open eyes of the mood's expression play
over the closed eyes of the sleep animation. The Asleep mood has no expression of its own, so
BuffComponent.get_mood_animation_param_name falls back to the Sim's next strongest mood.

While the facial overlay of a Sim in the Asleep mood is being refreshed, it is given the Fine mood, whose expression EA
masks out completely. The overlay is refreshed on every mood change, so the Sim's expression returns on waking. Sleep
animations that depend on mood, such as laughing or crying in bed, set it outside that refresh and still get the real
one. Sims who sleep without the Asleep mood (hospital patients, recharging Servos, pets) are unaffected.
"""

from codebleu_loose_ends.guard import Fix, Hook, Requirement

MOOD_ASLEEP = 27149
FACIAL_OVERLAY_MOOD = 11495
MASKED_EXPRESSION = 'fine'

_refreshing = []
stats = {'expressions masked': 0}


def _mask(sim, asm, actor_name):
    """Gives the facial overlay being refreshed the masked expression if its Sim is asleep; returns whether it did."""
    if not _refreshing or _refreshing[-1] is not sim or sim.get_mood().guid64 != MOOD_ASLEEP:
        return False
    asm.set_parameter('mood', MASKED_EXPRESSION)
    asm.set_actor_parameter(actor_name, sim, 'mood', MASKED_EXPRESSION)
    stats['expressions masked'] += 1
    return True


def _make_update_overlay(original):
    def update_overlay(self):
        if not FIX.active or getattr(self._overlay_animation, 'guid64', None) != FACIAL_OVERLAY_MOOD:
            return original(self)
        _refreshing.append(self._sim)
        try:
            return original(self)
        finally:
            _refreshing.pop()
    update_overlay.__wrapped__ = original
    return update_overlay


def _make_set_mood_asm_parameter(original):
    def set_mood_asm_parameter(self, asm, actor_name):
        if FIX.active:
            try:
                if _mask(self, asm, actor_name):
                    return
            except Exception as e:
                FIX.fault(e)
        return original(self, asm, actor_name)
    set_mood_asm_parameter.__wrapped__ = original
    return set_mood_asm_parameter


def _build():
    from sims.sim import Sim
    from animation.animation_overlay import AnimationOverlay
    from animation.animation_overlay_component import AnimationOverlayComponent
    return [
        Hook(AnimationOverlay, 'update_overlay', 0x23f4eedb50670687, _make_update_overlay),
        Hook(Sim, 'set_mood_asm_parameter', 0x2e0d6706f744803b, _make_set_mood_asm_parameter)], [
        Requirement(AnimationOverlayComponent, 'handle_event', 0x6b619176ac8b15cd),
        Requirement(AnimationOverlayComponent, 'update_animation_overlays', 0xfb509de4e118e9bc)]


FIX = Fix('sleeping_eyes', 'Sleeping Sims keep their eyes closed', _build)
