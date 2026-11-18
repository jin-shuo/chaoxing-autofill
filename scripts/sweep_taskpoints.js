/* 学习通「任务点清扫器」——一次注入，扫完当前章节所有小节的外链任务点。
 *
 * 用法（推荐走 console_run.py）：
 *   python console_run.py --js-file sweep_taskpoints.js --window Edge \
 *       --open --click-bottom --allow-paste --readback --wait 30
 * 之后保持面板打开，换章节只需再跑一次（去掉 --open / --allow-paste）。
 *
 * 三个 mode：
 *   iframe  隐藏 iframe 并发触发（默认，最快，不弹标签，referer 正确）
 *   popup   window.open 真实弹窗（最贴近人手点击，会开一堆标签）
 *   collect 只收集不触发（先用它摸清这一章到底有多少个外链任务点）
 * 也可以在控制台先设 window.__CX_MODE = 'collect' 再跑，不必改文件。
 *
 * 注意：本文件会被 console_run.py 压成一行，所以只能用块注释，禁止任何行注释。
 */
(async () => {
  var CFG = {
    mode: (window.__CX_MODE || 'iframe'),
    tabDelay: (window.__CX_TAB_DELAY || 1600),
    fireGap: 250,
    keepFrames: 8000,
    restoreTab: true
  };

  var sleep = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };

  var docs = function () {
    var out = [];
    var take = function (w, tag) {
      try { if (w && w.document) { out.push(w.document); } } catch (e) {}
    };
    take(window);
    for (var i = 0; i < window.frames.length; i++) { take(window.frames[i]); }
    return out;
  };

  var collect = function () {
    var seen = {};
    var order = [];
    docs().forEach(function (d) {
      var as = d.querySelectorAll('a[href*="outlink/redirect"]');
      for (var i = 0; i < as.length; i++) {
        var u = as[i].href;
        if (u && !seen[u]) { seen[u] = true; order.push(u); }
      }
    });
    return order;
  };

  var segTabs = function () {
    return Array.prototype.slice.call(
      document.querySelectorAll('li[role="option"][title]')
    );
  };

  var realClick = function (el) {
    ['mousedown', 'mouseup', 'click'].forEach(function (t) {
      el.dispatchEvent(new MouseEvent(t, { bubbles: true, cancelable: true, view: window }));
    });
  };

  var report = { mode: CFG.mode, tabs: [], total: 0, fired: 0, urls: [] };
  var all = {};
  var allList = [];

  var tabs = segTabs();
  if (!tabs.length) {
    copy('NO_SEGMENT_TABS: 当前页没有小节标签，确认在「学生学习页面」且章节已展开');
    return;
  }

  var startTitle = '';
  for (var i = 0; i < tabs.length; i++) {
    var t = tabs[i];
    var name = (t.getAttribute('title') || t.textContent || '').trim();
    if (i === 0) { startTitle = name; }
    realClick(t);
    await sleep(CFG.tabDelay);
    var found = collect();
    var added = 0;
    for (var j = 0; j < found.length; j++) {
      if (!all[found[j]]) { all[found[j]] = true; allList.push(found[j]); added++; }
    }
    report.tabs.push({ tab: name, inTab: found.length, added: added, urls: found });
  }

  report.total = allList.length;
  report.urls = allList;

  if (tabs.length > 1) {
    var sigs = {};
    report.tabs.forEach(function (x) { sigs[x.urls.join('|')] = 1; });
    if (Object.keys(sigs).length === 1 && report.tabs[0].inTab > 0) {
      report.warn = '每个小节读到的链接完全一样，小节可能没切过去：改 CFG.mode 为 popup 重试，或手动确认小节标签是否被点中';
    }
  }

  if (CFG.restoreTab && tabs.length) {
    var back = Array.prototype.filter.call(segTabs(), function (el) {
      return (el.getAttribute('title') || '').trim() === startTitle;
    })[0];
    if (back) { realClick(back); await sleep(600); }
  }

  if (CFG.mode === 'collect') {
    copy(JSON.stringify(report, null, 1));
    return;
  }

  if (!allList.length) {
    copy(JSON.stringify(report, null, 1));
    return;
  }

  if (CFG.mode === 'popup') {
    for (var k = 0; k < allList.length; k++) {
      try { window.open(allList[k], '_blank'); } catch (e) {}
      await sleep(CFG.fireGap);
    }
    report.fired = allList.length;
  } else {
    var frames = [];
    for (var m = 0; m < allList.length; m++) {
      var f = document.createElement('iframe');
      f.setAttribute('referrerpolicy', 'no-referrer-when-downgrade');
      f.style.cssText = 'position:fixed;left:-99999px;top:-99999px;width:1px;height:1px;border:0';
      f.src = allList[m];
      document.body.appendChild(f);
      frames.push(f);
      await sleep(CFG.fireGap);
    }
    report.fired = allList.length;
    setTimeout(function () {
      frames.forEach(function (x) { try { x.remove(); } catch (e) {} });
    }, CFG.keepFrames);
  }

  copy(JSON.stringify(report, null, 1));
})();
