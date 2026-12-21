def check(page, exported):
    assert exported["scenario"]["backlog"] == 27
    page.get_by_label("Replay time").fill("48")
    assert sum(int(x) for x in page.locator(".snapshot b").all_text_contents()) == 27
    page.get_by_label("SLA status").select_option("pending")
    assert page.locator(".jobs tbody tr").count() == 12
    page.get_by_role("button", name="Use baseline").click()
    page.get_by_text("Within both targets").wait_for()
    page.get_by_label("Swing l1").fill("1")
    page.get_by_text("Add a volume change").click()
    page.get_by_label("Rule", exact=True).select_option("mail")
    page.get_by_label("Shift", exact=True).select_option("Swing")
    page.get_by_label("Volume percent").fill("250")
    page.get_by_role("button", name="Add change").click()
    page.get_by_role("button", name="Replay plan").click()
    page.get_by_text("Capacity review needed").wait_for()
    assert page.locator(".metrics b").last.inner_text() == "27"
    page.get_by_role("button", name="Remove 1").click()
    assert not page.locator(".adjust").count()
