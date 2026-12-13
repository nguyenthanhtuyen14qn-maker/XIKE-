//+------------------------------------------------------------------+
//| XikeLich.mq5 - MT5 service for the XIKE bridge                     |
//| Reads the economic calendar built into MT5 every second and writes |
//| actual / forecast / previous values to the common file             |
//| xike_lich.json, so the XIKE bridge can show them in the app and    |
//| push them to the phone a few seconds after the news is released.   |
//| Install: cai_dat.ps1 copies and compiles this file. Then in MT5:   |
//| Navigator > Services > right click XikeLich > Add service > OK.    |
//+------------------------------------------------------------------+
#property service
#property copyright "XIKE"
#property version   "1.00"
#property description "XIKE: economic calendar values (actual when released) for the XIKE bridge"

input int InpDaysBack   = 7;    // days of released news to write
input int InpHoursAhead = 36;   // hours of upcoming news to write

string g_curs[] = {"USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "CNY"};

// JSON string: escape quotes / backslash, write every non ASCII char as \uXXXX (file stays pure ASCII)
string Esc(const string s)
  {
   string o = "";
   int n = StringLen(s);
   for(int i = 0; i < n; i++)
     {
      ushort ch = StringGetCharacter(s, i);
      if(ch == 34 || ch == 92)
         o += "\\" + ShortToString(ch);
      else
         if(ch < 32 || ch > 126)
            o += StringFormat("\\u%04X", (int)ch);
         else
            o += ShortToString(ch);
     }
   return o;
  }

// calendar values are stored multiplied by 10^6, LONG_MIN = no value
string Num(const long v)
  {
   if(v == LONG_MIN)
      return "null";
   return DoubleToString((double)v / 1000000.0, 6);
  }

// trade server time minus UTC (calendar times are in trade server time), rounded to 15 minutes
long ServerOffset()
  {
   long off = (long)TimeTradeServer() - (long)TimeGMT();
   return (long)MathRound(off / 900.0) * 900;
  }

bool WriteSnapshot(const ulong cid)
  {
   long off = ServerOffset();
   datetime now_srv = TimeTradeServer();
   datetime from = now_srv - InpDaysBack * 86400;
   datetime to = now_srv + InpHoursAhead * 3600;
   string body = "";
   int cnt = 0, err = 0;
   for(int c = 0; c < ArraySize(g_curs); c++)
     {
      MqlCalendarValue vals[];
      ResetLastError();
      int n = CalendarValueHistory(vals, from, to, NULL, g_curs[c]);
      if(n <= 0)
        {
         if(GetLastError() != 0)
            err = GetLastError();
         continue;
        }
      for(int i = 0; i < n; i++)
        {
         if(vals[i].actual_value == LONG_MIN && vals[i].forecast_value == LONG_MIN && vals[i].prev_value == LONG_MIN)
            continue;                                   // speeches, meetings: no numbers
         MqlCalendarEvent ev;
         if(!CalendarEventById(vals[i].event_id, ev))
            continue;
         if(ev.importance == CALENDAR_IMPORTANCE_NONE)
            continue;
         string row = "{\"id\":" + IntegerToString((long)vals[i].id) +
                      ",\"t\":" + IntegerToString((long)vals[i].time - off) +
                      ",\"cur\":\"" + g_curs[c] + "\"" +
                      ",\"code\":\"" + Esc(ev.event_code) + "\"" +
                      ",\"name\":\"" + Esc(ev.name) + "\"" +
                      ",\"imp\":\"" + EnumToString(ev.importance) + "\"" +
                      ",\"a\":" + Num(vals[i].actual_value) +
                      ",\"f\":" + Num(vals[i].forecast_value) +
                      ",\"p\":" + Num(vals[i].prev_value) +
                      ",\"rp\":" + Num(vals[i].revised_prev_value) +
                      ",\"unit\":\"" + EnumToString(ev.unit) + "\"" +
                      ",\"mult\":\"" + EnumToString(ev.multiplier) + "\"" +
                      ",\"dig\":" + IntegerToString((long)ev.digits) + "}";
         if(cnt > 0)
            body += ",\n";
         body += row;
         cnt++;
        }
     }
   string js = "{\"v\":1,\"at\":" + IntegerToString((long)TimeGMT()) +
               ",\"off\":" + IntegerToString(off) +
               ",\"cid\":" + IntegerToString((long)cid) +
               ",\"err\":" + IntegerToString(err) +
               ",\"build\":" + IntegerToString(TerminalInfoInteger(TERMINAL_BUILD)) +
               ",\"events\":[\n" + body + "\n]}";
   int h = FileOpen("xike_lich.tmp", FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON);
   if(h == INVALID_HANDLE)
      return false;
   FileWriteString(h, js);
   FileClose(h);
   return FileMove("xike_lich.tmp", FILE_COMMON, "xike_lich.json", FILE_COMMON | FILE_REWRITE);
  }

void OnStart()
  {
   Print("XikeLich: writing MT5 economic calendar to ", TerminalInfoString(TERMINAL_COMMONDATA_PATH), "\\Files\\xike_lich.json");
   ulong change_id = 0;
   MqlCalendarValue first[];
   CalendarValueLast(change_id, first);                 // first call only returns the current change id
   bool dirty = true;
   datetime last_write = 0;
   while(!IsStopped())
     {
      MqlCalendarValue ch[];
      ulong id = change_id;
      int n = CalendarValueLast(id, ch);
      if(n > 0 || (id != 0 && id != change_id))
         dirty = true;                                  // new actual / forecast / revision
      if(id != 0)
         change_id = id;
      if(dirty || TimeLocal() - last_write >= 30)      // heartbeat every 30 s so the bridge knows we are alive
        {
         if(WriteSnapshot(change_id))
           {
            dirty = false;
            last_write = TimeLocal();
           }
        }
      Sleep(1000);
     }
   Print("XikeLich: stopped");
  }
//+------------------------------------------------------------------+
