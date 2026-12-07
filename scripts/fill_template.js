// 学习通作业填写模板 —— 复制本文件，只改上面两个配置对象即可。
//
// 用法：
//   python console_run.py --js-file my_answers.js --readback
//
// 设计要点（都是踩过坑换来的，别改）：
//   1. 幂等校正：先读当前状态再比对，只切换不一致的。页面会保留上次作答，
//      盲点会取消掉本来就对的选项。
//   2. 选中判断统一用 check_answer 子串：多选题是 check_answer_dx，
//      判断题/单选题是 check_answer，用子串可同时覆盖。
//   3. 事件必须派发完整 mousedown/mouseup/click 序列，单个 .click() 不生效。
//   4. 简答与填空的可见编辑区是 iframe 内的 body，旁边的 textarea 是
//      vis=N h=0 的隐藏同步域；只写 textarea 页面上一个字都不会显示。
(function () {
  // ================= 配置区：按实际题目改这里 =================
  // 客观题：题号 -> 选项字母串（多选如 'ACD'，判断/单选如 'B'）
  var OBJ = {
    '1': 'ABCD',
    '2': 'ABC'
  };

  // 主观题：题号 -> 文本（简答题、填空题都放这里）
  var TXT = {
    '11': '第一，……第四，……',
    '15': '民心相通'
  };
  // ==========================================================

  var q = [...document.querySelectorAll('.questionLi')];
  var log = [];

  function pick(n) {
    var qi = q[+n - 1];
    if (!qi) { log.push(n + ':NOQ'); return null; }
    return qi;
  }

  // ---- 客观题：幂等校正 ----
  Object.keys(OBJ).forEach(function (n) {
    var qi = pick(n);
    if (!qi) return;
    var ab = [...qi.querySelectorAll('.answerBg')];
    var tgt = OBJ[n];

    ab.forEach(function (x, j) {
      var letter = 'ABCDEFGH'[j];
      var s = x.querySelector('span');
      if (!s) return;
      var on = s.className.indexOf('check_answer') > -1;
      var want = tgt.indexOf(letter) > -1;
      if (on !== want) {
        ['mousedown', 'mouseup', 'click'].forEach(function (t) {
          s.dispatchEvent(new MouseEvent(t, { bubbles: true, cancelable: true, view: window }));
        });
      }
    });

    log.push(n + ':' + ab.map(function (x) {
      var s = x.querySelector('span');
      return s && s.className.indexOf('check_answer') > -1 ? '1' : '0';
    }).join(''));
  });

  // ---- 主观题：写 iframe 编辑区 + 同步隐藏域 ----
  Object.keys(TXT).forEach(function (n) {
    var qi = pick(n);
    if (!qi) return;
    var v = TXT[n];
    var ifr = qi.querySelector('iframe');
    var ta = qi.querySelector('textarea');
    var hit = '';

    if (ifr && ifr.contentDocument) {
      try {
        var d = ifr.contentDocument;
        d.body.innerHTML = '';
        // 长文本按句号分段，短答案单段
        var parts = v.length > 50 ? v.split('。').filter(function (s) { return s.trim(); }) : [v];
        parts.forEach(function (sent) {
          var p = d.createElement('p');
          p.textContent = v.length > 50 ? sent + '。' : sent;
          d.body.appendChild(p);
        });
        hit = 'ed';
      } catch (e) {
        hit = 'edErr';
      }
    }

    if (ta) {
      ta.value = v;
      ta.dispatchEvent(new Event('input', { bubbles: true }));
      ta.dispatchEvent(new Event('change', { bubbles: true }));
      if (!hit) hit = 'tx';
    }

    if (!hit) {
      var ip = qi.querySelector('input:not([type=hidden])');
      if (ip) {
        ip.value = v;
        ip.dispatchEvent(new Event('input', { bubbles: true }));
        hit = 'in';
      } else {
        hit = 'NOEL';
      }
    }

    var got = '';
    try {
      got = ifr && ifr.contentDocument ? String(ifr.contentDocument.body.innerText.length) : String(v.length);
    } catch (e) { got = '?'; }
    log.push(n + ':' + hit + got);
  });

  var summary = log.join(' ');
  console.log('FILL RESULT >> ' + summary);
  try { copy(summary); } catch (e) { /* 非控制台环境 */ }
  return summary;
})()
