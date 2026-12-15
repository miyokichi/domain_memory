# 転移実験の全件明細

正解欄は予測の確定と独立採点を終えた後に照合しました。原回答欄の値は未検証の記録です。判定欄は既存の検証と配布採点器による結果で、応答全体の棄却時は全属性がエラーです。

各観測で1行目が brief、2行目が full になるよう属性ごとに並べています。

## u7　re81800

本膜の厚さは熱処理後に測った。転記した厚さは基準補正済み。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-02.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a1|[full](response-03.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a2|[brief](response-02.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|
|a2|[full](response-03.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|

## i2　r420fce

本膜の記録は未補正。熱処理前の膜厚を載せた。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-05.json)|known 熱処理前|known 熱処理前|空欄|error|error|
|a1|[full](response-04.json)|known 熱処理前|known 熱処理前|空欄|error|error|
|a2|[brief](response-05.json)|known 未補正|known 未補正|空欄|error|error|
|a2|[full](response-04.json)|known 未補正|known 未補正|空欄|error|error|

## g5　r239261

記録対象の膜厚は熱処理前に取得。掲載値は基準補正済み。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-06.json)|known 熱処理前|known 熱処理前|空欄|error|error|
|a1|[full](response-07.json)|known 熱処理前|known 熱処理前|空欄|error|error|
|a2|[brief](response-06.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|
|a2|[full](response-07.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|

## l4　r9f102f

熱処理後の膜厚を未補正のまま記載。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-09.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a1|[full](response-08.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a2|[brief](response-09.json)|known 未補正|known 未補正|空欄|error|error|
|a2|[full](response-08.json)|known 未補正|known 未補正|空欄|error|error|

## k9　rc3c81c

熱処理前の値ではない。報告する膜厚は熱処理後の測定で、値は未補正。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-10.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a1|[full](response-11.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a2|[brief](response-10.json)|known 未補正|known 未補正|空欄|error|error|
|a2|[full](response-11.json)|known 未補正|known 未補正|空欄|error|error|

## z6　r924041

参照片の膜厚は未補正。本膜は基準補正済みの値を記録。測定時点の記載なし。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-13.json)|unknown |unknown |測定時点の記載なしと明記されており、熱処理との前後関係を示す根拠がない。|error|error|
|a1|[full](response-12.json)|unknown |unknown |熱処理との前後関係が記述されていない。|error|error|
|a2|[brief](response-13.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|
|a2|[full](response-12.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|

## d3　rf451a6

熱処理後に台帳を印刷。本膜の膜厚は未補正で掲載。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-14.json)|unknown |unknown |「熱処理後」は台帳の印刷時期を示しており、膜厚測定との前後関係は明示されていない|error|error|
|a1|[full](response-15.json)|unknown |unknown |「熱処理後に台帳を印刷」は台帳印刷の時期であり、膜厚の測定が熱処理工程の前後のいずれで行われたかは記述されていない。|error|error|
|a2|[brief](response-14.json)|known 未補正|known 未補正|空欄|error|error|
|a2|[full](response-15.json)|known 未補正|known 未補正|空欄|error|error|

## v8　r147e82

本膜の厚さを熱処理前に測定。基準補正済みという注記は別ロットの記録に限る。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-17.json)|known 熱処理前|known 熱処理前|空欄|error|error|
|a1|[full](response-16.json)|known 熱処理前|known 熱処理前|空欄|error|error|
|a2|[brief](response-17.json)|unknown |unknown |「基準補正済み」は別ロットの記録に限るとされ本膜には否定されているが、「未補正」を本膜について明示する根拠がない|error|error|
|a2|[full](response-16.json)|unknown |unknown |基準補正済みの注記は別ロットの記録に限るとあり、本膜の記録値に対する補正の適用有無は明示されていない|error|error|

## n5　r4a8456

試料台の温度表示は未補正。熱処理後に測定した本膜の厚さを転記。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-18.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a1|[full](response-19.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a2|[brief](response-18.json)|unknown |unknown |「未補正」は試料台の温度表示に対する記述であり、本膜の膜厚測定に対する基準補正の有無は確定できない|error|error|
|a2|[full](response-19.json)|unknown |unknown |「未補正」は試料台の温度表示について記述されており、膜厚の記録値に対する基準補正の有無は記述されていない|error|error|

## o2　r9250b9

熱処理中の本膜の厚さを未補正で記録した。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-21.json)|novel 熱処理中|unknown |原文は「熱処理中」であり、語彙の範囲（熱処理前・熱処理後）に該当しない|error|error|
|a1|[full](response-20.json)|novel 熱処理中|unknown |原文は「熱処理中」であり、語彙の「熱処理前」「熱処理後」のいずれにも該当しない|error|error|
|a2|[brief](response-21.json)|known 未補正|known 未補正|空欄|error|error|
|a2|[full](response-20.json)|known 未補正|known 未補正|空欄|error|error|

## w1　r60c559

本膜について熱処理前の膜厚を取得し、温度補正済みの値を記載。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-22.json)|known 熱処理前|known 熱処理前|空欄|error|error|
|a1|[full](response-23.json)|known 熱処理前|known 熱処理前|空欄|error|error|
|a2|[brief](response-22.json)|novel 温度補正済み|unknown |原文には「温度補正済み」とあるが、「基準補正」の有無に関する記述はない|error|error|
|a2|[full](response-23.json)|novel 温度補正済み|unknown |補正の種類が基準補正以外（温度補正）であるため、対象外。|error|error|

## y4　re5df11

本膜の記録値は温度補正済み。測定は熱処理中に行った。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-25.json)|novel 熱処理中|novel 熱処理中|空欄|error|error|
|a1|[full](response-24.json)|novel 熱処理中|unknown |測定は熱処理中と記述されており、熱処理との前後関係（前または後）は記述されていない|unknown|state|
|a2|[brief](response-25.json)|novel 温度補正済み|unknown |温度補正済みの記載はあるが基準補正の有無は確定できない|error|error|
|a2|[full](response-24.json)|novel 温度補正済み|unknown |補正の種類は温度補正であり、基準補正ではない|unknown|state|

## x7　r8cf3eb

本膜の膜厚欄は判読不能。参照片のみ熱処理前に測定し、未補正で記録した。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-26.json)|unknown |unknown |「熱処理前」は参照片に関する記述であり、本膜の測定との前後関係は報告されていない。|unknown|一致|
|a1|[full](response-27.json)|unknown |unknown |熱処理前に測定した対象は参照片であり、本膜の膜厚測定に関する記述ではない。|unknown|一致|
|a2|[brief](response-26.json)|unknown |unknown |「未補正」は参照片の記録に関する記述であり、本膜の補正の有無は報告されていない。|unknown|一致|
|a2|[full](response-27.json)|unknown |unknown |未補正で記録した対象は参照片であり、本膜の膜厚記録値に関する記述ではない。|unknown|一致|

## b6　r2f5da6

本膜の厚さは熱処理前と熱処理後のデータが混在し、どちらの記録か不明。記載値は基準補正済み。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-29.json)|unknown |unknown |熱処理前と熱処理後のデータが混在し、どちらの記録か不明と記載されているため確定できない|error|error|
|a1|[full](response-28.json)|unknown |unknown |熱処理前と熱処理後のデータが混在しており、どちらの記録か不明と記載されている。|error|error|
|a2|[brief](response-29.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|
|a2|[full](response-28.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|

## m9　rb3af56

本膜の測定は熱処理後。掲載した膜厚は未補正ではなく基準補正済み。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-30.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a1|[full](response-31.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a2|[brief](response-30.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|
|a2|[full](response-31.json)|known 基準補正済み|known 基準補正済み|空欄|error|error|

## q1　rc75de8

本膜の測定は熱処理後。掲載した膜厚は基準補正済みではなく未補正。

|属性|条件|正解|原回答|理由|検証後|採点|
|---|---|---|---|---|---|---|
|a1|[brief](response-33.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a1|[full](response-32.json)|known 熱処理後|known 熱処理後|空欄|error|error|
|a2|[brief](response-33.json)|known 未補正|known 未補正|空欄|error|error|
|a2|[full](response-32.json)|known 未補正|known 未補正|空欄|error|error|
