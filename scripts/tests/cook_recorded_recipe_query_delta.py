"""Exact Cook completion recorded-recipe row query typing correction."""
OLD='''        let recordedRecipe = app.descendants(matching: .any).matching(
            NSPredicate(format: "identifier BEGINSWITH %@", "tracker.recipe.")
        ).firstMatch'''
NEW='''        // In-library rows in the Cooked-that-day sheet are Buttons (CookingTrackerView),
        // so a typed query resolves in the AX server. The previous descendants(.any) +
        // BEGINSWITH scan took 16.2s for one label read (run 46123536284, job
        // 140913022733) and pushed the test past its execution-time allowance.
        let recordedRecipe = app.buttons.matching(
            NSPredicate(format: "identifier BEGINSWITH %@", "tracker.recipe.")
        ).firstMatch'''
def restore(path,raw):
    from offline_banner_lookup_delta import restore as restore_offline_banner_lookup
    raw = restore_offline_banner_lookup(path.split(':',1)[-1], raw)
    if path.split(':',1)[-1]!='AteUITests/AteUITests.swift':return raw
    binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
    if NEW not in text:
        assert text.count(OLD)==1
        return raw
    assert text.count(NEW)==1
    text=text.replace(NEW,OLD,1)
    return text.encode() if binary else text
