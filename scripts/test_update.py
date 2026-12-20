"""Offline parser fixtures: synthetic data only, never shipped as dashboard data."""
import unittest, calendar, io, zipfile
from update_data import discover,parse_total,parse_stations

class ParserTests(unittest.TestCase):
    def test_discovery(self):
        h='''<a href="https://web.metro.taipei/RidershipPerStation/202611_cht.ods">11月</a><a href="https://web.metro.taipei/RidershipCounts/c/11511.htm">11月</a>'''
        self.assertEqual(set(discover(h)['2026-11']),{'stations','ridership'})
    def test_total(self):
        h='<table>'+''.join(f'<tr><td>115/11/{i}</td><td>一</td><td>2,000,000</td></tr>' for i in range(1,31))+'<tr><td>當月總計</td><td>60,000,000</td></tr></table>'
        self.assertEqual(parse_total(h,'2026-11'),60000000)
        with self.assertRaises(ValueError):parse_total(h.replace('60,000,000','61,000,000'),'2026-11')
    def test_station_ods(self):
        def row(vals):
            return '<table:table-row>'+''.join(f'<table:table-cell><text:p>{v}</text:p></table:table-cell>' for v in vals)+'</table:table-row>'
        xml='''<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:spreadsheet><table:table>'''+row(['車站','進站日平均','出站日平均'])+''.join(row([f'測試車點{i}',150000-i*1000,150000-i*1000]) for i in range(65))+'''</table:table></office:spreadsheet></office:body></office:document-content>'''
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('content.xml',xml)
        records=parse_stations(b.getvalue(),'https://web.metro.taipei/RidershipPerStation/202611_cht.ods','2026-11')
        self.assertEqual(len(records),65);self.assertEqual(records[0]['daily_average'],300000); self.assertIsNone(records[0]['monthly_total'])
    def test_invalid_station(self):
        with self.assertRaises(Exception):parse_stations(b'bad','test.ods','2026-11')
if __name__=='__main__': unittest.main()
