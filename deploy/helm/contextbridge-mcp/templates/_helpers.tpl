{{- define "contextbridge-mcp.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "contextbridge-mcp.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "contextbridge-mcp.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}
