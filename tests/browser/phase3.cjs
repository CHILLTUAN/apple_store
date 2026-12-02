/* Invoked by the isolated Flask/SQL runner in phase3_browser.py. */
const assert = require("node:assert/strict");
const { randomUUID } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { base, passwords } = JSON.parse(fs.readFileSync(0, "utf8"));
assert.equal(new URL(base).hostname, "127.0.0.1");

async function run() {
  const browser = await chromium.launch();
  const evidence = path.resolve("docs/phase-3/evidence");
  fs.mkdirSync(evidence, { recursive: true });
  const errors = [];
  const tag = randomUUID().slice(0, 8);
  let views = 0;
  const pages = {};
  async function visit(page, path) {
    const response = await page.goto(base + path);
    assert.equal(response.status(), 200, path);
    await page.waitForLoadState("load");
  }
  async function submit(page, button, path) {
    await Promise.all([page.waitForURL(base + path), button.click()]);
    await page.waitForLoadState("load");
  }
  async function navigateForm(page, selector) {
    await Promise.all([page.waitForNavigation(), page.locator(selector).click()]);
    await page.waitForLoadState("load");
  }
  async function layout(page, path) {
    await visit(page, path);
    const issues = await page.evaluate(async () => {
      const broken = [];
      for (const img of document.querySelectorAll("img[src]")) {
        try { await img.decode(); } catch { broken.push(img.pathname || img.getAttribute("src")); }
      }
      return { broken, overflow: document.documentElement.scrollWidth > innerWidth };
    });
    assert.deepEqual(issues, { broken: [], overflow: false }, path + " at " + page.viewportSize().width);
    views++;
  }
  try {
    for (const [role, landing] of [["customer", "/"], ["staff", "/staff/"], ["admin", "/admin/"]]) {
      const context = await browser.newContext({viewport: {width: 1440, height: 960}});
      const page = await context.newPage();
      pages[role] = page;
      page.setDefaultTimeout(6000);
      page.on("pageerror", err => errors.push(err.message));
      page.on("response", r => { if (r.status() >= 400) errors.push(r.status() + " " + new URL(r.url()).pathname); });
      await page.addInitScript(() => { window.print = () => { window.printRequested = true; }; });
      await visit(page, "/login");
      await page.locator("#username").fill("demo_" + role);
      await page.locator("#password").fill(passwords["demo_" + role]);
      await submit(page, page.locator(".auth-panel button.primary"), landing);
      await page.reload();
      assert.equal(new URL(page.url()).pathname, landing);
      await page.screenshot({path: path.join(evidence, role + "-desktop.png"), fullPage: true});
    }
    const { customer: c, staff: s, admin: a } = pages;
    async function place() {
      await visit(c, "/products/8");
      await submit(c, c.getByRole("link", {name:"Bạc", exact:true}), "/products/6");
      await submit(c, c.locator(".buy-product-button"), "/cart");
      await submit(c, c.locator(".checkout-link"), "/checkout");
      await c.locator("[name=shipping_address]").fill("Địa chỉ thử nghiệm Phase 3");
      await submit(c, c.locator(".checkout-form button[type=submit]"), "/orders/*/confirmation/*");
      assert(await c.evaluate(() => window.printRequested));
      return Number(new URL(c.url()).pathname.split("/")[2]);
    }
    async function status(id, target, confirm = false) {
      await visit(s, "/staff/orders");
      const button = s.locator('form[action="/staff/orders/' + id + '/status"] button').filter({hasText:target});
      if (confirm) s.once("dialog", dialog => dialog.accept());
      await Promise.all([s.waitForNavigation(), button.click()]);
    }
    const delivered = await place();
    await visit(c, "/account/orders");
    assert.match(await c.locator(".customer-order-card").first().innerText(), /Chờ duyệt/);
    await visit(c, "/account/notifications");
    assert.match(await c.locator(".notification-list").innerText(), /chờ duyệt/);
    const revenue = async () => {
      await visit(a, "/admin/");
      return Number((await a.locator(".stat-card").first().locator("strong").innerText()).replace(/\D/g, ""));
    };
    const before = await revenue();
    await status(delivered, "Duyệt đơn");
    await status(delivered, "Hoàn thành đơn", true);
    await visit(c, "/account/orders/" + delivered);
    assert.match(await c.locator(".customer-invoice").innerText(), /Đã giao/);
    assert.match(await c.locator(".customer-invoice").innerText(), /Chưa thanh toán/);
    await visit(c, "/account/notifications");
    assert.match(await c.locator(".notification-list").innerText(), /hoàn tất/);
    await navigateForm(c, ".notification-read-button");
    assert.equal(await c.locator(".notification-card.is-unread").count(), 0);
    const delta = (await revenue()) - before;

    const cancelled = await place();
    await status(cancelled, "Duyệt đơn");
    await status(cancelled, "Hủy giao", true);
    await visit(c, "/account/orders/" + cancelled);
    assert.match(await c.locator(".customer-invoice").innerText(), /Đã hủy/);
    assert.equal((await revenue()) - before, delta);
    await visit(s, "/staff/orders/" + delivered + "/invoice");
    await s.getByRole("button", {name:/In \/ Lưu hóa đơn/}).click();
    assert(await s.evaluate(() => window.printRequested));
    await s.emulateMedia({media:"print"});
    assert.equal(await s.locator("#staff-sidebar").isVisible(), false);
    const pdf = await s.pdf({format:"A4"});
    assert.equal(pdf.subarray(0, 5).toString(), "%PDF-");
    await s.emulateMedia({media:"screen"});

    // Create a disposable account through the Admin UI, then exercise every edit form.
    const qaName = "qa_" + tag;
    await visit(a, "/admin/users/new");
    await a.locator('[name=full_name]').fill("Demo QA");
    await a.locator('[name=username]').fill(qaName);
    await a.locator('[name=password]').fill(randomUUID());
    await submit(a, a.locator(".form-actions button"), "/admin/users");
    const userRow = a.locator("tr").filter({hasText:qaName});
    const editUser = await userRow.locator("a[href$='/edit']").getAttribute("href");
    const perms = await userRow.locator("a[href$='/permissions']").getAttribute("href");
    await visit(a, editUser);
    await a.locator('[name=full_name]').fill("Demo QA cập nhật");
    await a.locator('[name=is_active]').selectOption("0");
    await submit(a, a.locator(".form-actions button"), "/admin/users");
    await visit(a, perms);
    await a.locator('[name=role]').selectOption("2");
    await submit(a, a.locator(".form-actions button"), "/admin/users");
    await visit(a, editUser);
    assert.equal(await a.locator("[name=role]").inputValue(), "2");
    assert.equal(await a.locator("[name=is_active]").inputValue(), "0");

    await visit(s, "/staff/categories/new");
    await s.locator("[name=category_name]").fill("QA " + tag);
    await s.locator("[name=slug]").fill("qa-" + tag);
    await submit(s, s.locator(".form-actions button"), "/staff/categories");
    const catRow = s.locator("tr").filter({hasText:"qa-" + tag});
    const catEdit = await catRow.locator("a[href$='/edit']").getAttribute("href");
    await visit(s, catEdit);
    await s.locator("[name=category_name]").fill("Demo " + tag);
    await submit(s, s.locator(".form-actions button"), "/staff/categories");
    await visit(s, "/staff/products/new");
    await s.locator("[name=product_name]").fill("Demo " + tag);
    await s.locator("[name=category_id]").selectOption({label:"Demo " + tag});
    await s.locator("[name=price]").fill("20000");
    await s.locator("[name=stock_quantity]").fill("3");
    await submit(s, s.locator(".form-actions button"), "/staff/products");
    const prodRow = s.locator("tr").filter({hasText:"Demo " + tag});
    const prodEdit = await prodRow.locator("a[href$='/edit']").getAttribute("href");
    await visit(s, prodEdit);
    assert.equal(await s.locator("[name=original_stock]").inputValue(), "3");
    await s.locator("[name=stock_quantity]").fill("4");
    await submit(s, s.locator(".form-actions button"), "/staff/products");
    await visit(s, prodEdit);
    assert.equal(await s.locator("[name=original_stock]").inputValue(), "4");
    await visit(s, "/staff/settings");
    await navigateForm(s, ".form-actions button");

    let groups = [
      [c, ["/", "/mac", "/search?q=Mac&min_price=1&sort=price_asc", "/search?q=no-such-demo", "/products/6", "/products/1", "/cart", "/account", "/account/edit", "/account/orders", "/account/orders/"+delivered, "/account/notifications"]],
      [a, ["/admin/", "/admin/products", "/admin/products?q=no-such-demo", "/admin/users", "/admin/users/new", editUser, perms, "/admin/revenue"]],
      [s, ["/staff/", "/staff/orders", "/staff/orders?q=no-such-demo", "/staff/orders/"+delivered+"/invoice", "/staff/products", "/staff/products/new", prodEdit, "/staff/categories", "/staff/categories/new", catEdit, "/staff/reports", "/staff/settings"]]
    ];
    for (const width of [320, 390, 768, 1440]) {
      for (const [page, paths] of groups) {
        await page.setViewportSize({width, height:900});
        for (const path of paths) await layout(page, path);
      }
      if (width <= 768) {
        await s.locator("[data-sidebar-open]").click();
        assert.equal(await s.locator("[data-sidebar-open]").getAttribute("aria-expanded"), "true");
        await s.keyboard.press("Escape");
        assert.equal(await s.locator("[data-sidebar-open]").getAttribute("aria-expanded"), "false");
      }
    }

    await visit(s, "/staff/products");
    s.once("dialog", dialog => dialog.dismiss());
    await prodRow.locator("form[action$='/delete'] button").click();
    assert(await prodRow.locator("form[action$='/delete'] button").isEnabled());
    s.once("dialog", dialog => dialog.accept());
    await Promise.all([s.waitForNavigation(), prodRow.locator("form[action$='/delete'] button").click()]);
    await visit(s, "/staff/categories");
    s.once("dialog", dialog => dialog.accept());
    await Promise.all([s.waitForNavigation(), catRow.locator("form[action$='/delete'] button").click()]);
    await visit(a, "/admin/users");
    a.once("dialog", dialog => dialog.accept());
    await Promise.all([a.waitForNavigation(), userRow.locator("form[action$='/delete'] button").click()]);
    for (const [page, path] of [[s,"/staff/"], [a,"/admin/"], [c,"/account"]]) {
      await visit(page, path);
      await submit(page, page.locator("form[action='/logout'] button").first(), "/login");
    }
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({delivered, cancelled, delta, views, pdfBytes:pdf.length}));
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error.message); process.exitCode = 1; });
