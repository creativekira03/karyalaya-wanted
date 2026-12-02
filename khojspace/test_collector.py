import json,unittest
from datetime import date
from bs4 import BeautifulSoup
from collect import extract,detail_hint

class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.now=date(2026,12,2)
        self.source={'name':'Fixture','photo_reuse':False}
        self.url='https://example.com/property/office-space-for-rent-satdobato-123'
        self.schema={'@type':'RealEstateListing','name':'Office space for rent in Satdobato','datePosted':'2026-11-20','description':'Four rooms. 4 rooms. Contact: 9841234567','address':{'addressLocality':'Satdobato, Lalitpur'},'offers':{'price':40000,'priceCurrency':'NPR'},'numberOfRooms':4,'geo':{'latitude':27.659,'longitude':85.325},'image':['https://example.com/actual-office.jpg','https://example.com/logo.png']}
    def page(self,title='Office space for rent in Satdobato',node=None):
        return BeautifulSoup('<h1>'+title+'</h1><script type="application/ld+json">'+json.dumps(self.schema if node is None else node)+'</script><footer>Phone: 9801111111</footer>','html.parser')
    def test_detail(self):
        p=extract(self.page(),self.url,self.source,self.now)
        self.assertEqual(p['rent'],40000);self.assertEqual(p['rooms'],4);self.assertEqual(p['phones'],['9841234567']);self.assertLess(p['distance'],.1);self.assertEqual(p['images'],[])
    def test_photo_permission(self):
        p=extract(self.page(),self.url,dict(self.source,photo_reuse=True),self.now)
        self.assertEqual(p['images'],['https://example.com/actual-office.jpg'])
    def test_old(self):self.assertIsNone(extract(self.page(node=dict(self.schema,datePosted='2026-09-30')),self.url,self.source,self.now))
    def test_unknown_date(self):
        n=dict(self.schema);del n['datePosted'];n['dateModified']='2026-12-01';self.assertIsNone(extract(self.page(node=n),self.url,self.source,self.now))
    def test_no_general_residential(self):
        n=dict(self.schema,description='Apartment for residential purpose.');self.assertIsNone(extract(self.page('Flat for rent in Satdobato',n),'https://example.com/flat-for-rent-satdobato',self.source,self.now))
    def test_not_category(self):self.assertFalse(detail_hint('https://example.com/category/offices-for-rent-lalitpur','Offices for rent'))
    def test_no_footer_contact(self):
        p=extract(self.page(node=dict(self.schema,description='4 rooms')),self.url,self.source,self.now);self.assertEqual(p['phones'],[])
    def test_unknown_rent(self):
        p=extract(self.page(node=dict(self.schema,offers={'price':25,'priceCurrency':'USD'})),self.url,self.source,self.now);self.assertIsNone(p['rent'])
    def test_no_sold(self):self.assertIsNone(extract(self.page('Office for rent in Satdobato - rented out'),self.url,self.source,self.now))
if __name__=='__main__':unittest.main()
