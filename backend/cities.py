"""States and cities, for the rules and for the filters."""
# state: {city: other ways to write it}
INDIA = {
    "Andhra Pradesh": {"Visakhapatnam": "vizag", "Vijayawada": "", "Guntur": "", "Tirupati": ""}, "Assam": {"Guwahati": ""},
    "Bihar": {"Patna": ""}, "Chandigarh": {"Chandigarh": ""}, "Chhattisgarh": {"Raipur": ""}, "Delhi": {"Delhi": ""},
    "Goa": {"Goa": "panaji|panjim"}, "Gujarat": {"Ahmedabad": "", "Gandhinagar": "", "Rajkot": "", "Surat": "", "Vadodara": ""},
    "Haryana": {"Faridabad": "", "Gurgaon": "gurugram"}, "Himachal Pradesh": {"Shimla": ""},
    "Jammu and Kashmir": {"Jammu": "", "Srinagar": ""}, "Jharkhand": {"Jamshedpur": "", "Ranchi": ""},
    "Karnataka": {"Bangalore": "bengaluru", "Hubli": "", "Mangalore": "mangaluru", "Mysore": "mysuru"},
    "Kerala": {"Kochi": "cochin", "Kozhikode": "calicut", "Thiruvananthapuram": "trivandrum", "Thrissur": ""},
    "Madhya Pradesh": {"Bhopal": "", "Gwalior": "", "Indore": "", "Jabalpur": ""},
    "Maharashtra": {"Aurangabad": "", "Kolhapur": "", "Mumbai": "bombay|thane", "Nagpur": "", "Nashik": "nasik",
                    "Pune": "pimpri|chinchwad|hinjewadi|hinjawadi", "Solapur": ""},
    "Odisha": {"Bhubaneswar": "", "Cuttack": ""}, "Puducherry": {"Puducherry": "pondicherry"},
    "Punjab": {"Amritsar": "", "Ludhiana": "", "Mohali": ""}, "Rajasthan": {"Jaipur": "", "Jodhpur": "", "Kota": "", "Udaipur": ""},
    "Tamil Nadu": {"Chennai": "", "Coimbatore": "", "Madurai": "", "Salem": "", "Tiruchirappalli": "trichy"},
    "Telangana": {"Hyderabad": "secunderabad", "Warangal": ""},
    "Uttar Pradesh": {"Agra": "", "Ghaziabad": "", "Kanpur": "", "Lucknow": "", "Noida": "", "Prayagraj": "", "Varanasi": ""},
    "Uttarakhand": {"Dehradun": ""}, "West Bengal": {"Kolkata": "", "Siliguri": ""}}
JAPAN = {
    "Aichi": {"Nagoya": "名古屋", "Toyota City": ""}, "Akita": {"Akita": "秋田"}, "Aomori": {"Aomori": "青森"}, "Chiba": {"Chiba": "千葉"},
    "Ehime": {"Matsuyama": "松山"}, "Fukui": {"Fukui": "福井"}, "Fukuoka": {"Fukuoka": "福岡", "Kitakyushu": "北九州"},
    "Fukushima": {"Fukushima": "福島"}, "Gifu": {"Gifu": "岐阜"}, "Gunma": {"Maebashi": "前橋", "Takasaki": "高崎"},
    "Hiroshima": {"Hiroshima": "広島"}, "Hokkaido": {"Sapporo": "札幌"}, "Hyogo": {"Himeji": "姫路", "Kobe": "神戸"},
    "Ibaraki": {"Mito": "水戸", "Tsukuba": "つくば"}, "Ishikawa": {"Kanazawa": "金沢"}, "Iwate": {"Morioka": "盛岡"},
    "Kagawa": {"Takamatsu": "高松"}, "Kagoshima": {"Kagoshima": "鹿児島"},
    "Kanagawa": {"Fujisawa": "藤沢", "Kawasaki": "川崎", "Yokohama": "横浜"}, "Kochi": {"Kochi": "高知"}, "Kumamoto": {"Kumamoto": "熊本"},
    "Kyoto": {"Kyoto": "京都"}, "Mie": {"Yokkaichi": "四日市"}, "Miyagi": {"Sendai": "仙台"}, "Miyazaki": {"Miyazaki": "宮崎"},
    "Nagano": {"Matsumoto": "松本", "Nagano": "長野"}, "Nagasaki": {"Nagasaki": "長崎"}, "Nara": {"Nara": "奈良"}, "Niigata": {"Niigata": "新潟"},
    "Oita": {"Oita": "大分"}, "Okayama": {"Okayama": "岡山"}, "Okinawa": {"Naha": "那覇"}, "Osaka": {"Osaka": "大阪", "Sakai": "堺市"},
    "Saga": {"Saga": "佐賀"}, "Saitama": {"Saitama": "埼玉"}, "Shiga": {"Otsu": "大津"}, "Shimane": {"Matsue": "松江"},
    "Shizuoka": {"Hamamatsu": "浜松", "Shizuoka": "静岡"}, "Tochigi": {"Utsunomiya": "宇都宮"}, "Tokushima": {"Tokushima": "徳島"},
    "Tokyo": {"Tokyo": "東京"}, "Tottori": {"Tottori": "鳥取"}, "Toyama": {"Toyama": "富山"}, "Wakayama": {"Wakayama": "和歌山"},
    "Yamagata": {"Yamagata": "山形"}, "Yamaguchi": {"Yamaguchi": "山口"}, "Yamanashi": {"Kofu": "甲府"}}
