# usage: api METHOD PATH [JSON]
api() { curl -s -X "$1" "http://127.0.0.1:8080$2" -H "Authorization: Bearer $(cat ${TOKEN_FILE:-admin.token})" -H 'Content-Type: application/json' ${3:+-d "$3"}; echo; }
