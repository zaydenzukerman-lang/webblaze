"""head 1208-145054-5bb0: leadfinder.site_contact_email = the business's own address printed on its site (no guesses)."""
import leadfinder as LF
def t(d, es): return LF.site_contact_email(d, es)[0]
def test_own_domain_role(): assert t("perfectchoiceroof.com", ["info@perfectchoiceroof.com"]) == "info@perfectchoiceroof.com"
def test_personal_beats_role(): assert t("toyo.com", ["info@toyo.com", "Mailto:Bob@TOYO.com​"]) == "bob@toyo.com"
def test_escape_junk_cleaned(): assert t("arauzroofing.com", ["info@arauzroofing.com\\\\\\"]) == "info@arauzroofing.com"
def test_brand_domain(): assert t("lombardacmiami.com", ["sales@lombardac.com"]) == "sales@lombardac.com"
def test_freemail_spelling_business(): assert t("taxprotechcorp.com", ["taxprotech7@gmail.com"]) == "taxprotech7@gmail.com"
def test_freemail_unrelated_refused(): assert t("justechit.com", ["someguy@gmail.com"]) == ""
def test_template_and_vendor_refused(): assert t("abc.com", ["press@abc.com", "contact@wpthemego.com", "team@serpnames.com"]) == ""
def test_subdomain_lead_refused(): assert t("aribooking.utilitymobileapps.com", ["contact@utilitymobileapps.com"]) == ""
def test_image_name_refused(): assert t("a.com", ["logo@2x.png"]) == ""
def test_reversed_antispam(): assert t("browardmedicalandrehab.com", ["moc.baherdnalacidemdraworb@kramrd"]) == "drmark@browardmedicalandrehab.com"   # be31
def test_normal_not_reversed(): assert LF.clean_email("ted.smith@x.com") == "ted.smith@x.com"
def test_placeholder_not_theirs(): assert not LF.email_is_theirs("acmeplumbing.com", "team@keen.io") and LF.email_is_theirs("acmeplumbing.com", "joe@acmeplumbingfl.com") and LF.email_is_theirs("x.com", "a@gmail.com")
if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"): f(); print("ok", k)
