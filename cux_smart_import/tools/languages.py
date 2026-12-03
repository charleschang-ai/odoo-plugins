def name_languages(env):
    """Codes of the languages the names of records can be read in.

    The installed languages, and English even when it is not installed: the
    names of records are always stored in English (the source of their
    translations) and the files of foreign customers and vendors are written
    in English ("Singapore", "Units") in a database set up in Chinese only.
    """
    codes = [code for code, _name in env["res.lang"].get_installed()]
    if "en_US" not in codes:
        codes.append("en_US")
    return codes
