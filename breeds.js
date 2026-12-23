/* 품종별 성견·성묘 참고 체중 (원문 단위 lb).
 * - 건강 체중·감량 목표가 아니라 품종 참고 범위다.
 * - null 은 "자료 없음"이다. 임의의 값으로 채우지 않는다.
 * - male / female 은 [하한, 상한], all 은 암수 구분이 없는 자료.
 * - upperExclusive: 원문이 "under"(미만)인 상한.
 * - 확인일 2026-12-23
 */
(() => {
  'use strict';
  const AKC = 'https://www.akc.org/expert-advice/nutrition/dog-breed-weight-chart/';
  const TICA = 'https://tica.org/breed/';
  const CFA_ASH = 'https://cfa.org/cats101/meet-the-american-shorthair/';

  const row = (id, ko, en, ja, male, female, all, extra) => ({
    id, name: { ko, en, ja }, male, female, all, ...extra,
  });
  const akc = (id, ko, en, ja, male, female, extra) => row(id, ko, en, ja, male, female, null, { org: 'AKC', url: AKC, ...extra });
  const tica = (id, ko, en, ja, male, female, all) => row(id, ko, en, ja, male, female, all, { org: 'TICA', url: TICA + id + '/' });
  const none = (id, ko, en, ja) => row(id, ko, en, ja, null, null, null, { org: null, url: null });

  const others = [
    none('small', '믹스·기타 (소형)', 'Mixed / other (small)', 'ミックス・その他（小型）'),
    none('medium', '믹스·기타 (중형)', 'Mixed / other (medium)', 'ミックス・その他（中型）'),
    none('large', '믹스·기타 (대형)', 'Mixed / other (large)', 'ミックス・その他（大型）'),
    none('unknown', '모름·목록에 없음', 'Unknown / not listed', '不明・一覧にない'),
  ];

  window.Breeds = {
    others,
    dog: [
      akc('pomeranian', '포메라니안', 'Pomeranian', 'ポメラニアン', [3, 7], [3, 7]),
      akc('poodle-toy', '토이 푸들', 'Toy Poodle', 'トイ・プードル', [4, 6], [4, 6]),
      akc('poodle-miniature', '미니어처 푸들', 'Miniature Poodle', 'ミニチュア・プードル', [10, 15], [10, 15]),
      akc('poodle-standard', '스탠더드 푸들', 'Standard Poodle', 'スタンダード・プードル', [60, 70], [40, 50]),
      akc('bichon-frise', '비숑 프리제', 'Bichon Frise', 'ビション・フリーゼ', [12, 18], [12, 18]),
      akc('shih-tzu', '시추', 'Shih Tzu', 'シー・ズー', [9, 16], [9, 16]),
      akc('maltese', '말티즈', 'Maltese', 'マルチーズ', [null, 7], [null, 7], { upperExclusive: true }),
      akc('chihuahua', '치와와', 'Chihuahua', 'チワワ', [null, 6], [null, 6]),
      akc('french-bulldog', '프렌치 불도그', 'French Bulldog', 'フレンチ・ブルドッグ', [null, 28], [null, 28], { upperExclusive: true }),
      akc('pug', '퍼그', 'Pug', 'パグ', [14, 18], [14, 18]),
      akc('dachshund-standard', '닥스훈트 (스탠더드)', 'Dachshund (Standard)', 'ダックスフンド（スタンダード）', [16, 32], [16, 32]),
      akc('cardigan-welsh-corgi', '웰시 코기 카디건', 'Cardigan Welsh Corgi', 'ウェルシュ・コーギー・カーディガン', [30, 38], [25, 34]),
      akc('border-collie', '보더 콜리', 'Border Collie', 'ボーダー・コリー', [30, 55], [30, 55]),
      akc('golden-retriever', '골든 리트리버', 'Golden Retriever', 'ゴールデン・レトリーバー', [65, 75], [55, 65]),
      akc('labrador-retriever', '래브라도 리트리버', 'Labrador Retriever', 'ラブラドール・レトリーバー', [65, 80], [55, 70]),
      akc('german-shepherd', '저먼 셰퍼드', 'German Shepherd', 'ジャーマン・シェパード', [65, 90], [50, 70]),
      akc('siberian-husky', '시베리안 허스키', 'Siberian Husky', 'シベリアン・ハスキー', [45, 60], [35, 50]),
      akc('great-dane', '그레이트 데인', 'Great Dane', 'グレート・デーン', [140, 175], [110, 140]),
    ],
    cat: [
      tica('abyssinian', '아비시니안', 'Abyssinian', 'アビシニアン', [7, 12], [6, 9], null),
      tica('british-shorthair', '브리티시 쇼트헤어', 'British Shorthair', 'ブリティッシュ・ショートヘア', null, null, [9, 18]),
      tica('scottish-fold', '스코티시 폴드', 'Scottish Fold', 'スコティッシュ・フォールド', null, null, [7, 10]),
      tica('ragdoll', '랙돌', 'Ragdoll', 'ラグドール', [15, 20], [10, 15], null),
      tica('devon-rex', '데본 렉스', 'Devon Rex', 'デボンレックス', [7, 9], [5, 7], null),
      tica('sphynx', '스핑크스', 'Sphynx', 'スフィンクス', null, null, [6, 12]),
      tica('bengal', '벵갈', 'Bengal', 'ベンガル', null, null, [6, 15]),
      tica('siamese', '샴', 'Siamese', 'シャム', null, null, [5, 8]),
      tica('oriental-shorthair', '오리엔탈 쇼트헤어', 'Oriental Shorthair', 'オリエンタル・ショートヘア', null, null, [5, 8]),
      tica('chartreux', '샤르트뢰', 'Chartreux', 'シャルトリュー', null, null, [12, 16]),
      tica('tonkinese', '통키니즈', 'Tonkinese', 'トンキニーズ', [8, 12], [6, 8], null),
      tica('ocicat', '오시캣', 'Ocicat', 'オシキャット', [10, 12], [8, 10], null),
      row('american-shorthair', '아메리칸 쇼트헤어', 'American Shorthair', 'アメリカン・ショートヘア', [11, 15], [8, 12], null, { org: 'CFA', url: CFA_ASH }),
      none('maine-coon', '메인쿤', 'Maine Coon', 'メインクーン'),
      none('persian', '페르시안', 'Persian', 'ペルシャ'),
      none('russian-blue', '러시안 블루', 'Russian Blue', 'ロシアンブルー'),
      none('korean-shorthair', '코리안 쇼트헤어', 'Korean Shorthair', 'コリアン・ショートヘア'),
    ],
  };
})();
