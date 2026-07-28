import pandas as pd
import json
import unicodedata



# vacancy = pd.read_csv('hoikuenaki.csv', encoding='cp932')
vacancy = pd.read_csv('hoikuenaki.csv', encoding='utf-8')
print(vacancy.shape)
print(vacancy.columns)
print(vacancy.head())

with open('hoikuen.json', encoding='utf-8') as f:
    geo = json.load(f)

rows = []
for feature in geo['features']:
    props = feature['properties'].copy()
    lon, lat = feature['geometry']['coordinates'][0], feature['geometry']['coordinates'][1]
    props['経度'] = float(lon)
    props['緯度'] = float(lat)
    rows.append(props)

facilities = pd.DataFrame(rows)
print(facilities.shape)
print(facilities[['保育園名', '所在地', '緯度', '経度']].head())

# ステップ3: 保育園名で結合する
# 末尾の注記行を除外(保育園名が空の行を捨てる)
vacancy = vacancy[vacancy['保育園名'].notna()].copy()
print('注記行を除いた件数:', vacancy.shape)

def normalize_name(name):
    if pd.isna(name):
        return name
    name = unicodedata.normalize('NFKC', name)   # 全角数字→半角などに統一
    name = name.replace('　', '').replace(' ', '')  # 全角/半角スペースを除去
    return name

vacancy['保育園名_key'] = vacancy['保育園名'].apply(normalize_name)
facilities['保育園名_key'] = facilities['保育園名'].apply(normalize_name)



merged = vacancy.merge(
    facilities[['保育園名_key', '所在地', '緯度', '経度', '地区']],
    on='保育園名_key',
    how='left',
    indicator=True
)

print(merged['_merge'].value_counts())

unmatched = merged[merged['_merge'] == 'left_only']
print(unmatched[['施設種別', '地区名', '保育園名']])


# 欠陥データの追加
manual_facilities = {
    'デイジー保育園　西麻布バイリンガル保育園': {
        '所在地': facilities.loc[facilities['保育園名'] == 'コスモス西麻布保育園', '所在地'].values[0],
        '緯度': facilities.loc[facilities['保育園名'] == 'コスモス西麻布保育園', '緯度'].values[0],
        '経度': facilities.loc[facilities['保育園名'] == 'コスモス西麻布保育園', '経度'].values[0],
        '地区': '麻布',
    },
    'ポピンズナーサリースクールうみ高輪ゲートウェイ駅前': {
        '所在地': '東京都港区高輪二丁目22番1号　THE LINKPILLAR 2 2・3階',
        '緯度': 35.637938,
        '経度': 139.741093,
        '地区': '高輪',
    },
    'トレジャーキッズしばうら保育園': {
        '所在地': '東京都港区芝浦四丁目19番1号　カナルサイド高浜',
        '緯度': 35.637695,
        '経度': 139.750600,
        '地区': '芝浦港南',
    },
}


# 正規化キーで再度対応させるため、manual_facilitiesのキーも正規化しておく
manual_facilities_normalized = {
    normalize_name(k): v for k, v in manual_facilities.items()
}

# unmatchedの行に対して、手動データを埋め込む
for idx, row in merged[merged['_merge'] == 'left_only'].iterrows():
    key = row['保育園名_key']
    if key in manual_facilities_normalized:
        info = manual_facilities_normalized[key]
        merged.loc[idx, '所在地'] = info['所在地']
        merged.loc[idx, '緯度'] = info['緯度']
        merged.loc[idx, '経度'] = info['経度']
        merged.loc[idx, '地区'] = info['地区']

# 最終確認: まだ埋まっていない行が無いか
still_missing = merged[merged['緯度'].isna()]
print('まだ座標が無い件数:', len(still_missing))
print(still_missing[['保育園名', '施設種別']])

# ファイル保存
# 作業用の列を整理
final_table = merged.drop(columns=['_merge', '保育園名_key'])

# CSVとして保存(Excelで開く可能性も考えてutf-8-sigにしておくと文字化けしにくい)
final_table.to_csv('table3_joined.csv', index=False, encoding='utf-8-sig')

# 地図アプリで使うことを見越して、GeoJSONとしても保存しておく
import json

features = []
for _, row in final_table.iterrows():
    features.append({
        "type": "Feature",
        "geometry": {
            "type": "Point",
            "coordinates": [row['経度'], row['緯度']]
        },
        "properties": row.drop(['緯度', '経度']).to_dict()
    })

geojson_output = {"type": "FeatureCollection", "features": features}

with open('table3_joined.json', 'w', encoding='utf-8') as f:
    json.dump(geojson_output, f, ensure_ascii=False, indent=2)

print('保存完了:', final_table.shape)