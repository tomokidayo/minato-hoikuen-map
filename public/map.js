// ピンの色: 空きあり=緑、満員=グレー
const COLOR_AVAILABLE = '#22c55e';
const COLOR_FULL = '#94a3b8';

// public/ から見た相対パスでデータを参照
const DATA_URL = '../table3_joined.json';

// --- アプリ全体の状態 ---
let map;                        // Leaflet の Map インスタンス
let allFeatures = [];           // GeoJSON から読み込んだ全保育園データ
let markers = [];               // 現在地図上に表示中の CircleMarker の配列
let selectedAge = 0;            // 現在選択中の年齢(0〜5)
let selectedDistrict = 'all';   // 現在選択中の地区('all' または '芝地区' など)

// --- 初期化 ---
async function init() {
  // L.map('map') で id="map" の要素に地図を描画
  // setView([緯度, 経度], ズームレベル) で初期表示位置を港区中心に設定
  map = L.map('map').setView([35.658, 139.751], 13);

  // タイル画像の提供元を指定。OSM は無料・APIキー不要
  // {s} はサブドメイン(a/b/c)、{z}/{x}/{y} はタイル座標
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    maxZoom: 19,
  }).addTo(map);

  // fetch() でローカルの GeoJSON を非同期取得
  // サーバー経由でないと CORS エラーになるため、python3 -m http.server で起動が必要
  const res = await fetch(DATA_URL);
  const geojson = await res.json();
  allFeatures = geojson.features; // features 配列を保持(再描画のたびに使い回す)

  setupControls(); // ボタンにイベントリスナーを登録
  renderMarkers(); // 初回描画
}

// --- ユーティリティ ---

// 指定年齢の空き人数を数値で返す
// props[`空き状況${age}歳[人]`] はテンプレートリテラルで動的にキーを組み立てている
// ?? は nullish coalescing: 値が null/undefined のときだけ右辺を使う
// || 0 は文字列 "0" → 数値 0 への変換と NaN ガードを兼ねている
function getVacancy(props, age) {
  return parseInt(props[`空き状況${age}歳[人]`] ?? 0) || 0;
}

// --- ポップアップの HTML を組み立てる ---
function makePopupContent(props) {
  // 0〜5 歳の行を動的生成してテーブルに埋め込む
  const ages = [0, 1, 2, 3, 4, 5];
  const rows = ages.map(a => {
    const v = props[`空き状況${a}歳[人]`] ?? '−'; // データ欠損時は '−' を表示
    const d = props[`定員${a}歳[人]`] ?? '−';
    const hasVacancy = parseInt(v) > 0;
    // CSS クラスで色を切り替える(.available=緑, .full=グレー)
    return `<tr>
      <td>${a}歳</td>
      <td>${d}人</td>
      <td class="${hasVacancy ? 'available' : 'full'}">${v}人</td>
    </tr>`;
  }).join('');

  // 備考フィールドが null の場合は表示しない
  const bikou = props['備考']
    ? `<p class="bikou">備考: ${props['備考']}</p>`
    : '';

  // テンプレートリテラルで HTML 文字列を返す(Leaflet が innerHTML として挿入する)
  return `
    <div class="popup">
      <h3>${props['保育園名']}</h3>
      <p class="shurui">${props['施設種別']} · ${props['地区名']}</p>
      <p class="address">${props['所在地'] ?? ''}</p>
      <table class="vacancy-table">
        <thead><tr><th>年齢</th><th>定員</th><th>空き</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      ${bikou}
    </div>
  `;
}

// --- マーカーを全消去して再描画する ---
function renderMarkers() {
  // 既存マーカーを地図から取り除いてリセット(フィルター切替のたびに呼ばれる)
  markers.forEach(m => map.removeLayer(m));
  markers = [];

  // 地区フィルター: 'all' なら全件、それ以外は地区名で絞り込む
  const filtered = selectedDistrict === 'all'
    ? allFeatures
    : allFeatures.filter(f => f.properties['地区名'] === selectedDistrict);

  let availableCount = 0;

  filtered.forEach(feature => {
    // GeoJSON の座標は [経度, 緯度] の順。Leaflet は [緯度, 経度] を受け取るので注意
    const [lon, lat] = feature.geometry.coordinates;
    const props = feature.properties;
    const vacancy = getVacancy(props, selectedAge);
    const color = vacancy > 0 ? COLOR_AVAILABLE : COLOR_FULL;

    if (vacancy > 0) availableCount++;

    // CircleMarker: 画像アイコンではなく円形の SVG マーカー
    // 通常の Marker と違い、ズームしても画面上のサイズが変わらない
    const marker = L.circleMarker([lat, lon], {
      radius: 8,          // 円の半径(px)
      fillColor: color,   // 塗り色
      color: '#fff',      // 枠線の色
      weight: 2,          // 枠線の太さ(px)
      opacity: 1,         // 枠線の不透明度
      fillOpacity: 0.9,   // 塗り色の不透明度
    });

    // クリックしたときに表示するポップアップを登録
    marker.bindPopup(makePopupContent(props), { maxWidth: 300 });
    marker.addTo(map);
    markers.push(marker); // あとで消せるように配列に保持
  });

  // 件数バッジを更新
  const badge = document.getElementById('count-badge');
  badge.textContent = `表示: ${filtered.length}件 / 空きあり: ${availableCount}件`;
}

// --- コントロールボタンにイベントを登録する ---
function setupControls() {
  // 年齢ボタン: クリックで active クラスを付け替え → selectedAge を更新 → 再描画
  document.querySelectorAll('.btn-age').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.btn-age').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      // data-age 属性(HTML側で設定)から年齢を取得
      selectedAge = parseInt(btn.dataset.age);
      renderMarkers();
    });
  });

  // 地区ボタン: 同様に active を付け替え → selectedDistrict を更新 → 再描画
  document.querySelectorAll('.btn-district').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.btn-district').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      // data-district 属性から地区名('all' または '芝地区' など)を取得
      selectedDistrict = btn.dataset.district;
      renderMarkers();
    });
  });
}

// スクリプト読み込み完了時に初期化を実行
init();
