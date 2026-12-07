// 学习通作业页结构画像：一次性摸清题型、控件、编辑器类型和选中状态标记。
//
// 用法：
//   python console_run.py --js-file probe_chaoxing.js --open --readback
//
// 结果通过 copy() 写入系统剪贴板，由 Python 端读回，避免控制台输出被截断。
(function () {
  var q = [...document.querySelectorAll('.questionLi')];
  var out = {
    url: location.href,
    title: document.title,
    total: q.length,
    counts: {},
    items: []
  };

  ['input', 'textarea', 'iframe', '[contenteditable]', '.answerBg', '.TiMu', '.questionLi']
    .forEach(function (s) { out.counts[s] = document.querySelectorAll(s).length; });

  q.forEach(function (qi, i) {
    var ab = [...qi.querySelectorAll('.answerBg')];
    var ifr = qi.querySelector('iframe');
    var ce = qi.querySelector('[contenteditable]');
    var ta = qi.querySelector('textarea');
    var inp = qi.querySelector('input');

    out.items.push({
      n: i + 1,
      ab: ab.length,
      // 只保留与选中判断相关的类名片段，看清 check_answer / check_answer_dx 的分布
      cls: ab.map(function (x) {
        var s = x.querySelector('span');
        if (!s) return 'NOSPAN';
        return s.className.split(' ').filter(function (c) {
          return c.indexOf('check_answer') > -1 || c.indexOf('num_option') > -1;
        }).join('/') || 'plain';
      }).join(','),
      ifr: ifr ? (ifr.offsetHeight > 0 ? 'vis' + ifr.offsetHeight : 'hid') : '-',
      ce: !!ce,
      tx: ta ? (ta.offsetHeight > 0 ? 'vis' : 'hid') : '-',
      input: inp ? inp.type + '/' + (inp.offsetHeight > 0 ? 'vis' : 'hid') : '-'
    });
  });

  var s = JSON.stringify(out);
  try { copy(s); } catch (e) { /* 非控制台环境无 copy() */ }
  console.log('probe done, ' + s.length + ' chars, copied=' + (typeof copy === 'function'));
  return out.total;
})()
