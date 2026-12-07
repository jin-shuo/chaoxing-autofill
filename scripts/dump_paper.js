// 整卷导出：把每道题的题型、题干、选项、输入控件一口气读出来，写进剪贴板。
//
// 用法：
//   python console_run.py --js-file dump_paper.js --no-click --readback
//
// 为什么要导出而不是看截图：题干和选项靠肉眼抄容易出错，而且填空题的
// input placeholder、简答题的编辑器类型只有 DOM 能准确告诉。
(function () {
  function clean(s) {
    return (s || '').replace(/\s+/g, ' ').replace(/^\s+|\s+$/g, '');
  }

  var qs = [].slice.call(document.querySelectorAll('.questionLi'));
  var out = { url: location.href, title: document.title, total: qs.length, items: [] };

  qs.forEach(function (qi, i) {
    // 题干：.TiMu 里常混着「（判断题）」这类题型标记和分值
    var stemEl = qi.querySelector('.TiMu') || qi.querySelector('.Zy_TItle');
    var stem = clean(stemEl ? stemEl.innerText : qi.innerText).slice(0, 400);

    // 选项：.answerBg 里第一个 span 是字母号，其余是要填的文字
    var opts = [].slice.call(qi.querySelectorAll('.answerBg')).map(function (ab) {
      var letter = clean(ab.querySelector('.num_option') ? ab.querySelector('.num_option').innerText : '');
      var sp = ab.querySelector('span');
      var cls = sp ? sp.className : '';
      var txt = clean(ab.innerText).replace(/^[A-Ha-h][\s.、:：]*/, '');
      return { letter: letter, text: txt, cls: cls };
    });

    // 输入控件：input / textarea / 富文本 iframe，各自记下可见性和提示词
    var inp = qi.querySelector('input[type=text], input:not([type])');
    var ta = qi.querySelector('textarea');
    var ifr = qi.querySelector('iframe');
    var ce = qi.querySelector('[contenteditable]');

    out.items.push({
      n: i + 1,
      stem: stem,
      opts: opts,
      // 题型推断：有选项就是选择题，有 input 就是填空题，有 iframe/ce 就是简答
      kind: opts.length ? (opts.length > 2 ? 'choice' : 'judge') : (inp ? 'blank' : 'essay'),
      input: inp ? { ph: inp.getAttribute('placeholder') || '', val: inp.value || '', vis: inp.offsetHeight > 0 } : null,
      ta: ta ? { vis: ta.offsetHeight > 0, len: (ta.value || '').length } : null,
      ifr: ifr ? { vis: ifr.offsetHeight > 0, h: ifr.offsetHeight } : null,
      ce: !!ce
    });
  });

  var s = JSON.stringify(out);
  try { copy(s); } catch (e) {}
  console.log('dump ok: ' + out.total + ' 题, ' + s.length + ' 字符');
  return out.total;
})()
