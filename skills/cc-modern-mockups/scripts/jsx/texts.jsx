#include "lib.jsxinc"
// Все тексты слоя Main с привязкой к монтажной области: arguments = [out.tsv]
// Столбцы: область, шрифт, кегль, заливка, стиль абзаца, достижим ли через дерево объектов (нет — текст лежит внутри огибающей), текст.
(function (argv) {
  app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;
  var doc = app.activeDocument, abs = artboardList(doc), rows = [], tfs = doc.textFrames, i, tf, ab, top, p, inEnv, a, st;
  for (i = 0; i < tfs.length; i++) {
    tf = tfs[i];
    try {
      top = topLayerOf(tf); if (!top || top.name !== 'Main') continue;
      inEnv = 'tree'; p = tf.parent;
      while (p && p.typename !== 'Layer') { if (p.typename === 'PluginItem') { inEnv = 'envelope'; break; } p = p.parent; }
      ab = artboardAt(abs, tf.geometricBounds);
      a = tf.textRange.characterAttributes; st = '';
      try { st = tf.paragraphs[0].paragraphStyles[0].name; } catch (e1) {}
      rows.push([ab ? ab.name + '#' + ab.n : '-', a.textFont.name, Math.round(a.size * 10) / 10, swatchLabel(a.fillColor), st, inEnv, norm(tf.contents).replace(/\n/g, '⏎').replace(/\t/g, ' ')].join('\t'));
    } catch (e) { rows.push('ERR\t' + e); }
  }
  writeText(argv[0], rows.join('\n') + '\n');
  return 'texts ' + rows.length + ' of ' + tfs.length;
})(arguments);
