| Configuration | Runs | Solved | Accepted on 1st attempt | Silent failures | Flagged failures | Mean reward | basic | standard | hard | out of scope |
|---|---|---|---|---|---|---|---|---|---|---|
| rule-based parser + verify/self-correct | 50 | 78% | 72% | 14% | 8% | 0.84 | 100% | 100% | 25% | 33% |
| rule-based + injected faults (p=0.4), 1 attempt | 150 | 43% | 41% | 9% | 48% | 0.70 | 58% | 53% | 8% | 33% |
| rule-based + injected faults (p=0.4) + verify/self-correct | 150 | 70% | 41% | 13% | 17% | 0.81 | 93% | 90% | 17% | 33% |

Failure causes (all runs): **rule-based parser + verify/self-correct**: understanding 11; **rule-based + injected faults (p=0.4), 1 attempt**: execution 1, planning 52, understanding 31; **rule-based + injected faults (p=0.4) + verify/self-correct**: planning 12, understanding 33

### Failures of the first configuration

| Task | Tier | Request | Outcome | Cause | Detail |
|---|---|---|---|---|---|
| h01 | hard | Disque de rayon 40 mm, épaisseur 5 mm | flagged_fail | understanding | ValueError: could not read diameter and height in: 'Disque de rayon 40 mm, épaisseur 5 mm' |
| h02 | hard | Plate 4 x 3 x 0.25 in with four 0.25 in holes | silent_fail | understanding | intent differs on: length, width, height, holes |
| h03 | hard | Plate 120 by 80 mm, 10 mm thick, with 4 holes of 8 mm | flagged_fail | understanding | ValueError: could not read L x W x H in: 'Plate 120 by 80 mm, 10 mm thick, with 4 holes of 8 mm' |
| h04 | hard | Plaque de 12 cm sur 8 cm, épaisseur 10 mm, avec 4 trous Ø8 | flagged_fail | understanding | ValueError: could not read L x W x H in: 'Plaque de 12 cm sur 8 cm, épaisseur 10 mm, avec 4 trous Ø8' |
| h07 | hard | Twelve 5 mm holes on a 200 x 100 x 6 mm plate | silent_fail | understanding | intent differs on: holes |
| h08 | hard | Bloc 70x70x30 mm percé de 4 trous de 8 mm sur 10 mm de profondeur | silent_fail | understanding | intent differs on: holes |
| h09 | hard | Bracket base 120 x 40 x 10 mm, two 9 mm holes, corners rounded with a 5 mm radius | silent_fail | understanding | intent differs on: fillet_radius |
| h10 | hard | Plaque 100 x 100 x 10 mm, 4 trous M8 (perçage 8,5 mm) | silent_fail | understanding | intent differs on: holes |
| h11 | hard | Disc, OD 90 mm, 10 mm thick, central bore 40 mm, 5 holes of 6 mm | flagged_fail | understanding | ValueError: could not read diameter and height in: 'Disc, OD 90 mm, 10 mm thick, central bore 40 mm, 5 holes of 6 mm' |
| o01 | out_of_scope | Équerre en L 80x60x40 mm, épaisseur 5 mm, avec 2 trous de 6 mm | false_accept | understanding | part returned for an unsupported request |
| o03 | out_of_scope | Plaque 100x50x5 mm avec un lamage de 12 mm pour vis M6 | false_accept | understanding | part returned for an unsupported request |
