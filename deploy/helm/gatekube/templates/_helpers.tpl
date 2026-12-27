{{- define "gatekube.fullname" -}}
{{- if contains .Chart.Name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "gatekube.labels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "gatekube.selector" -}}
app.kubernetes.io/name: {{ .root.Chart.Name }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{- define "gatekube.image" -}}
{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}
{{- end -}}

{{- define "gatekube.kafkaBootstrap" -}}
{{- if .Values.kafka.enabled -}}
{{ include "gatekube.fullname" . }}-kafka:9092
{{- else -}}
{{ required "kafka.bootstrap is required when kafka.enabled=false" .Values.kafka.bootstrap }}
{{- end -}}
{{- end -}}

{{/* env + envFrom shared by every app container */}}
{{- define "gatekube.appEnv" -}}
envFrom:
  - configMapRef:
      name: {{ include "gatekube.fullname" . }}-config
env:
  - name: DATABASE_URL
    valueFrom:
      secretKeyRef: {name: {{ .Values.existingSecret }}, key: DATABASE_URL}
  - name: GROQ_API_KEY
    valueFrom:
      secretKeyRef: {name: {{ .Values.existingSecret }}, key: GROQ_API_KEY, optional: true}
{{- with .Values.extraEnv }}
{{ toYaml . }}
{{- end }}
{{- end -}}

{{- define "gatekube.appVolumeMounts" -}}
volumeMounts:
  - {name: data, mountPath: /data}
  - {name: tmp, mountPath: /tmp}
{{- with .Values.extraVolumeMounts }}
{{ toYaml . }}
{{- end }}
{{- end -}}

{{- define "gatekube.appVolumes" -}}
volumes:
  - {name: data, emptyDir: {}}
  - {name: tmp, emptyDir: {}}
{{- with .Values.extraVolumes }}
{{ toYaml . }}
{{- end }}
{{- end -}}
