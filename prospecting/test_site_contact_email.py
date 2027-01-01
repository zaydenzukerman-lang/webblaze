"""head 1208-145054-5bb0: leadfinder.site_contact_email = the business's own address printed on its site (no guesses)."""
import leadfinder as LF
def t(d, es): return LF.site_contact_email(d, es)[0]
def test_own_domain_role(): assert t("acmechoiceroof.com", ["info@acmechoiceroof.com"]) == "info@acmechoiceroof.com"
def test_personal_beats_role(): assert t("acmetoy.com", ["info@acmetoy.com", "Mailto:Bob@ACMETOY.com​"]) == "bob@acmetoy.com"
def test_escape_junk_cleaned(): assert t("acmeroofing.com", ["info@acmeroofing.com\\\\\\"]) == "info@acmeroofing.com"
def test_brand_domain(): assert t("acmecoolmiami.com", ["sales@acmecool.com"]) == "sales@acmecool.com"
def test_freemail_spelling_business(): assert t("acmetaxprocorp.com", ["acmetaxpro7@gmail.com"]) == "acmetaxpro7@gmail.com"
def test_freemail_unrelated_refused(): assert t("acmetechit.com", ["someguy@gmail.com"]) == ""
def test_template_and_vendor_refused(): assert t("abc.com", ["press@abc.com", "contact@acmethemes.com", "team@acmenames.com"]) == ""
def test_subdomain_lead_refused(): assert t("aribooking.acmemobileapps.com", ["contact@acmemobileapps.com"]) == ""
def test_image_name_refused(): assert t("a.com", ["logo@2x.png"]) == ""
def test_reversed_antispam(): assert t("acmemedicalandrehab.com", ["moc.baherdnalacidememca@kramrd"]) == "drmark@acmemedicalandrehab.com"   # be31
def test_normal_not_reversed(): assert LF.clean_email("ted.smith@x.com") == "ted.smith@x.com"
def test_placeholder_not_theirs(): assert not LF.email_is_theirs("acmeplumbing.com", "team@acmetemplate.io") and LF.email_is_theirs("acmeplumbing.com", "joe@acmeplumbingfl.com") and LF.email_is_theirs("x.com", "a@gmail.com")
if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"): f(); print("ok", k)
