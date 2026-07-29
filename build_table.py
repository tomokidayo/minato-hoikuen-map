import pandas as pd
import json
import unicodedata

# =============================================================================
# テーブル①: 空き状況CSV の読み込み
# =============================================================================
# hoikuenaki.csv は UTF-8 で保存されている(cp932 で開くと文字化けする)
vacancy = pd.read_csv('hoikuenaki.csv', encoding='utf-8')
print(vacancy.shape)
print(vacancy.columns)
print(vacancy.head())

# =============================================================================
# テーブル②: 認可保育園等一覧 GeoJSON の読み込み
# =============================================================================
# GeoJSON は features の配列。各要素が1件の保育園に対応する
# geometry.coordinates は [経度, 緯度] の順(GeoJSON の仕様)
with open('hoikuen.json', encoding='utf-8') as f:
    geo = json.load(f)

rows = []
for feature in geo['features']:
    props = feature['properties'].copy()
    # coordinates[0]=経度, coordinates[1]=緯度 を properties に展開してフラット化する
    lon, lat = feature['geometry']['coordinates'][0], feature['geometry']['coordinates'][1]
    props['経度'] = float(lon)
    props['緯度'] = float(lat)
    rows.append(props)

facilities = pd.DataFrame(rows)
print(facilities.shape)
print(facilities[['保育園名', '所在地', '緯度', '経度']].head())

# =============================================================================
# テーブル③: 空き状況 × 施設一覧 を「保育園名」で結合する
# =============================================================================

# CSV の末尾にバージョン情報などの注記行が含まれている場合があるため、
# 「保育園名が空(NaN)の行」を除外してから結合する
vacancy = vacancy[vacancy['保育園名'].notna()].copy()
print('注記行を除いた件数:', vacancy.shape)

def normalize_name(name):
    """保育園名の表記ゆれを正規化する。
    - NFKC 正規化: 全角数字・英字 → 半角(例: ４→4)
    - スペース除去: 全角/半角スペースを削除(例: 「そら　高輪」→「そら高輪」)
    """
    if pd.isna(name):
        return name
    name = unicodedata.normalize('NFKC', name)
    name = name.replace('　', '').replace(' ', '')
    return name

# 結合キーとして正規化した名前列を追加
vacancy['保育園名_key'] = vacancy['保育園名'].apply(normalize_name)
facilities['保育園名_key'] = facilities['保育園名'].apply(normalize_name)

# left join: 空き状況(左)を全件保持し、施設一覧から座標を付け加える
# indicator=True で _merge 列が生成され、マッチ状況(both/left_only)を確認できる
merged = vacancy.merge(
    facilities[['保育園名_key', '所在地', '緯度', '経度', '地区']],
    on='保育園名_key',
    how='left',
    indicator=True
)

print(merged['_merge'].value_counts())

# left_only = 名前がマッチせず、座標が付かなかった園
unmatched = merged[merged['_merge'] == 'left_only']
print(unmatched[['施設種別', '地区名', '保育園名']])

# =============================================================================
# 手動補完: 施設一覧に存在しない園(改名・新設)の座標を個別に設定する
# =============================================================================
# 2つのデータの更新時点が異なる(2025年4月 vs 2026年7月)ために発生するズレで、
# 詳細は README.md の「結合時に発生した問題と対応」を参照。
manual_facilities = {
    # 旧名「コスモス西麻布保育園」が 2026年4月に改名。施設一覧には旧名しかないため座標を流用
    'デイジー保育園　西麻布バイリンガル保育園': {
        '所在地': facilities.loc[facilities['保育園名'] == 'コスモス西麻布保育園', '所在地'].values[0],
        '緯度': facilities.loc[facilities['保育園名'] == 'コスモス西麻布保育園', '緯度'].values[0],
        '経度': facilities.loc[facilities['保育園名'] == 'コスモス西麻布保育園', '経度'].values[0],
        '地区': '麻布',
    },
    # 2026年4月開園の新設園。公式サイトから住所・座標を調査して追加
    'ポピンズナーサリースクールうみ高輪ゲートウェイ駅前': {
        '所在地': '東京都港区高輪二丁目22番1号　THE LINKPILLAR 2 2・3階',
        '緯度': 35.637938,
        '経度': 139.741093,
        '地区': '高輪',
    },
    # 2026年4月開園の新設園。Google Maps での目視確認による概算座標
    'トレジャーキッズしばうら保育園': {
        '所在地': '東京都港区芝浦四丁目19番1号　カナルサイド高浜',
        '緯度': 35.637695,
        '経度': 139.750600,
        '地区': '芝浦港南',
    },
}

# 手動補完データのキーも正規化しておく(マッチングを確実にするため)
manual_facilities_normalized = {
    normalize_name(k): v for k, v in manual_facilities.items()
}

# left_only の行に対して、手動データで座標を埋める
for idx, row in merged[merged['_merge'] == 'left_only'].iterrows():
    key = row['保育園名_key']
    if key in manual_facilities_normalized:
        info = manual_facilities_normalized[key]
        merged.loc[idx, '所在地'] = info['所在地']
        merged.loc[idx, '緯度'] = info['緯度']
        merged.loc[idx, '経度'] = info['経度']
        merged.loc[idx, '地区'] = info['地区']

# 最終確認: まだ座標が埋まっていない行が残っていないか
still_missing = merged[merged['緯度'].isna()]
print('まだ座標が無い件数:', len(still_missing))
print(still_missing[['保育園名', '施設種別']])

# =============================================================================
# ファイル保存
# =============================================================================

# 作業用の中間列(_merge, 保育園名_key)を取り除く
final_table = merged.drop(columns=['_merge', '保育園名_key'])

# CSV: utf-8-sig(BOM 付き UTF-8)にするとExcelで開いたとき文字化けしにくい
final_table.to_csv('table3_joined.csv', index=False, encoding='utf-8-sig')

# GeoJSON: 地図アプリ(Leaflet)が直接 fetch して使う形式
# pandas の NaN は Python の float('nan') になり、json.dump がそのまま NaN と書いてしまう。
# NaN は標準 JSON として不正(ブラウザが parse エラーになる)ため、None → null に変換する
def _clean(v):
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        # 文字列など isna() が TypeError を出す型はそのまま返す
        pass
    return v

features = []
for _, row in final_table.iterrows():
    features.append({
        "type": "Feature",
        "geometry": {
            "type": "Point",
            # GeoJSON の仕様では coordinates は [経度, 緯度] の順
            "coordinates": [row['経度'], row['緯度']]
        },
        # 緯度・経度は geometry に移したので properties からは除外
        "properties": {k: _clean(v) for k, v in row.drop(['緯度', '経度']).items()}
    })

geojson_output = {"type": "FeatureCollection", "features": features}

# ensure_ascii=False: 日本語をエスケープせずそのまま書く
with open('table3_joined.json', 'w', encoding='utf-8') as f:
    json.dump(geojson_output, f, ensure_ascii=False, indent=2)

print('保存完了:', final_table.shape)
