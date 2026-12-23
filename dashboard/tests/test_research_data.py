import sys, unittest, tempfile, shutil
from pathlib import Path
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from data_logic import load_data, metrics, verify_reference, PRED, ALERT

class LockedResultsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d,cls.t,cls.h,cls.ci=load_data()

    def test_reference(self):
        verify_reference(self.h,self.t)
        self.assertEqual(len(self.t),312)
        self.assertEqual(self.t.Reference_Records.sum(),6786)
        self.assertEqual(self.h.Week_End.max(),pd.Timestamp('2024-12-06'))

    def test_calendar(self):
        self.assertEqual(self.d.Test_Year.value_counts().to_dict(),{2025:1352,2026:546})
        self.assertEqual(self.d.Horizon_Days.value_counts().to_dict(),{28:1794,30:104})
        cross=self.d[self.d.Target_Week_Start.dt.month.ne(self.d.Target_Week_End.dt.month)]
        self.assertGreater(len(cross),0)
        self.assertTrue(cross.Target_Month.eq(cross.Target_Week_End.dt.month).all())

    def test_prediction_and_alerts(self):
        self.assertEqual(int(self.d[ALERT].sum()),268)
        self.assertEqual(int(self.d.Actual_Alert.sum()),223)
        m=metrics(self.d).iloc[0]
        self.assertEqual((m.TP,m.FP,m.FN,m.TN),(131,137,92,1538))
        self.assertAlmostEqual(m.MAE,15.527742813659282)
        self.assertAlmostEqual(m.RMSE,31.134258270599585)
        self.assertAlmostEqual(m.F1_Score,0.5336048879837068)

    def test_tampered_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'data'
            shutil.copytree(ROOT/'data',dest)
            p=dest/'Outbreak_Thresholds_LOCKED.csv'
            p.write_bytes(p.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'integrity'):
                load_data(dest)

    def test_scope_metrics(self):
        d=self.d[(self.d.District=='Colombo')&(self.d.Test_Year==2025)]
        row=metrics(d).iloc[0]
        self.assertEqual(row.N,52)
        self.assertAlmostEqual(row.MAE,66.66230411893115)

if __name__=='__main__':unittest.main()
