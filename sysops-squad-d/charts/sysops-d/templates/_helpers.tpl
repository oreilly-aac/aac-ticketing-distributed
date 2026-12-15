{{/*
Shared templates for the Sysops Squad D subcharts. Helm loads every template in the chart tree
into one namespace, so the service, database, broker and SPA subcharts under charts/ include
these by name.
*/}}

{{- define "sysops.labels" -}}
app.kubernetes.io/name: {{ .Values.name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/part-of: sysops-d
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- if .Values.domain }}
sysops.dijure.com/domain: {{ .Values.domain }}
{{- end }}
{{- if .Values.quantum }}
sysops.dijure.com/quantum: {{ .Values.quantum }}
{{- end }}
{{- if .Values.language }}
sysops.dijure.com/language: {{ .Values.language }}
{{- end }}
{{- end }}

{{- define "sysops.selectorLabels" -}}
app.kubernetes.io/name: {{ .Values.name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/* Istio-friendly pod labels: app and version drive the mesh telemetry's workload naming. */}}
{{- define "sysops.podLabels" -}}
{{ include "sysops.selectorLabels" . }}
app: {{ .Values.name }}
version: {{ .Values.image.tag | default .Values.global.image.tag | quote }}
app.kubernetes.io/part-of: sysops-d
{{- if .Values.domain }}
sysops.dijure.com/domain: {{ .Values.domain }}
{{- end }}
{{- if .Values.quantum }}
sysops.dijure.com/quantum: {{ .Values.quantum }}
{{- end }}
{{- end }}

{{- define "sysops.podAnnotations" -}}
{{- if .Values.global.istio.holdApplicationUntilProxyStarts }}
proxy.istio.io/config: '{ "holdApplicationUntilProxyStarts": true }'
{{- end }}
{{- if and .Values.global.observability.prometheusAnnotations .Values.metricsPath }}
prometheus.io/scrape: "true"
prometheus.io/port: "8080"
prometheus.io/path: {{ .Values.metricsPath | quote }}
{{- end }}
{{- end }}

{{/* Application image reference: [registry/]repository:tag. */}}
{{- define "sysops.image" -}}
{{- $registry := .Values.global.image.registry -}}
{{- $tag := .Values.image.tag | default .Values.global.image.tag -}}
{{- if $registry }}{{ $registry }}/{{ end }}{{ .Values.image.repository }}:{{ $tag }}
{{- end }}

{{/* Whether PodMonitors can be rendered: value on and the Operator CRD present. */}}
{{- define "sysops.podMonitorsEnabled" -}}
{{- if and .Values.global.observability.podMonitors (.Capabilities.APIVersions.Has "monitoring.coreos.com/v1/PodMonitor") -}}
true
{{- end -}}
{{- end }}

{{/* The domain database this service is configured for, as the values map. */}}
{{- define "sysops.db" -}}
{{- index .Values.global.databases .Values.database | toYaml -}}
{{- end }}

{{/* The uniform DB_URL every service publishes: postgresql://host:port/db, no credentials. */}}
{{- define "sysops.dbUrl" -}}
{{- $db := index .Values.global.databases .Values.database -}}
postgresql://{{ $db.host }}:{{ $db.port }}/{{ $db.name }}
{{- end }}

{{/*
Deployment for an application service (Python or Java). The service's own values say which
domain database it reaches (.Values.database), whether it uses the broker (.Values.broker) and
its language (.Values.language); everything else comes from global.
*/}}
{{- define "sysops.service.deployment" -}}
{{- $db := index .Values.global.databases .Values.database -}}
{{- $tracing := .Values.global.observability.tracing -}}
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Values.name }}
  labels:
    {{- include "sysops.labels" . | nindent 4 }}
spec:
  replicas: {{ .Values.replicaCount }}
  selector:
    matchLabels:
      {{- include "sysops.selectorLabels" . | nindent 6 }}
  template:
    metadata:
      labels:
        {{- include "sysops.podLabels" . | nindent 8 }}
      annotations:
        {{- include "sysops.podAnnotations" . | nindent 8 }}
    spec:
      containers:
        - name: {{ .Values.name }}
          image: {{ include "sysops.image" . | quote }}
          imagePullPolicy: {{ .Values.global.image.pullPolicy }}
          ports:
            - name: http
              containerPort: 8080
              protocol: TCP
          env:
            # The data-ownership contract: one uniform variable, the same name on all six
            # services, read by the fitness function to learn which database each one reaches.
            - name: DB_URL
              value: {{ include "sysops.dbUrl" . | quote }}
            - name: DB_USER
              valueFrom:
                secretKeyRef:
                  name: {{ $db.host }}-credentials
                  key: username
            - name: DB_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: {{ $db.host }}-credentials
                  key: password
            {{- if .Values.broker }}
            - name: RABBITMQ_HOST
              value: {{ .Values.global.broker.host | quote }}
            - name: RABBITMQ_PORT
              value: {{ .Values.global.broker.port | quote }}
            - name: RABBITMQ_USER
              valueFrom:
                secretKeyRef:
                  name: {{ .Values.global.broker.host }}-credentials
                  key: username
            - name: RABBITMQ_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: {{ .Values.global.broker.host }}-credentials
                  key: password
            {{- end }}
            - name: OTEL_SERVICE_NAME
              value: {{ .Values.name | quote }}
            {{- if $tracing.enabled }}
            {{- if eq .Values.language "java" }}
            # Spring Boot 4.x key (management.opentelemetry.tracing.export.otlp.endpoint), full path.
            - name: MANAGEMENT_OPENTELEMETRY_TRACING_EXPORT_OTLP_ENDPOINT
              value: {{ printf "%s/v1/traces" (trimSuffix "/" $tracing.otlpEndpoint) | quote }}
            - name: TRACING_SAMPLING_PROBABILITY
              value: {{ $tracing.samplingProbability | quote }}
            {{- else }}
            # OpenTelemetry SDK: base URL, the exporter appends /v1/traces.
            - name: OTEL_EXPORTER_OTLP_ENDPOINT
              value: {{ trimSuffix "/" $tracing.otlpEndpoint | quote }}
            - name: OTEL_EXPORTER_OTLP_PROTOCOL
              value: http/protobuf
            - name: OTEL_TRACES_SAMPLER
              value: parentbased_traceidratio
            - name: OTEL_TRACES_SAMPLER_ARG
              value: {{ $tracing.samplingProbability | quote }}
            {{- end }}
            {{- end }}
            {{- with .Values.extraEnv }}
            {{- toYaml . | nindent 12 }}
            {{- end }}
          startupProbe:
            httpGet:
              path: /actuator/health/liveness
              port: http
            periodSeconds: 5
            failureThreshold: {{ .Values.startupFailureThreshold | default 36 }}
          readinessProbe:
            httpGet:
              path: /actuator/health/readiness
              port: http
            periodSeconds: 10
            timeoutSeconds: 3
          livenessProbe:
            httpGet:
              path: /actuator/health/liveness
              port: http
            periodSeconds: 20
            timeoutSeconds: 3
          resources:
            {{- toYaml .Values.resources | nindent 12 }}
{{- end }}

{{- define "sysops.service.service" -}}
apiVersion: v1
kind: Service
metadata:
  name: {{ .Values.name }}
  labels:
    {{- include "sysops.labels" . | nindent 4 }}
spec:
  type: ClusterIP
  selector:
    {{- include "sysops.selectorLabels" . | nindent 4 }}
  ports:
    - name: http
      port: 8080
      targetPort: http
      protocol: TCP
      appProtocol: http
{{- end }}

{{/*
One PodMonitor per application service. The relabeling stamps the pod's app.kubernetes.io/name
label (the service's name) onto a `service` metric label so every series is attributable.
*/}}
{{- define "sysops.service.podmonitor" -}}
{{- if include "sysops.podMonitorsEnabled" . }}
apiVersion: monitoring.coreos.com/v1
kind: PodMonitor
metadata:
  name: {{ .Values.name }}
  labels:
    {{- include "sysops.labels" . | nindent 4 }}
spec:
  selector:
    matchLabels:
      {{- include "sysops.selectorLabels" . | nindent 6 }}
  namespaceSelector:
    matchNames:
      - {{ .Release.Namespace }}
  podMetricsEndpoints:
    - port: http
      path: {{ .Values.metricsPath | default "/actuator/prometheus" }}
      interval: {{ .Values.global.observability.scrapeInterval }}
      relabelings:
        - sourceLabels: [__meta_kubernetes_pod_label_app_kubernetes_io_name]
          targetLabel: service
        - sourceLabels: [__meta_kubernetes_pod_label_sysops_dijure_com_domain]
          targetLabel: domain
{{- end }}
{{- end }}

{{/* A PostgreSQL domain database: Secret, Deployment, Service. */}}
{{- define "sysops.database.all" -}}
{{- $db := index .Values.global.databases .Values.database -}}
apiVersion: v1
kind: Secret
metadata:
  name: {{ $db.host }}-credentials
  labels:
    {{- include "sysops.labels" . | nindent 4 }}
type: Opaque
stringData:
  username: {{ $db.user | quote }}
  password: {{ $db.password | quote }}
  database: {{ $db.name | quote }}
---
apiVersion: v1
kind: Service
metadata:
  name: {{ $db.host }}
  labels:
    {{- include "sysops.labels" . | nindent 4 }}
spec:
  type: ClusterIP
  selector:
    {{- include "sysops.selectorLabels" . | nindent 4 }}
  ports:
    - name: tcp-postgres
      port: {{ $db.port }}
      targetPort: 5432
      protocol: TCP
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Values.name }}
  labels:
    {{- include "sysops.labels" . | nindent 4 }}
spec:
  replicas: 1
  strategy:
    type: Recreate
  selector:
    matchLabels:
      {{- include "sysops.selectorLabels" . | nindent 6 }}
  template:
    metadata:
      labels:
        {{- include "sysops.podLabels" . | nindent 8 }}
    spec:
      containers:
        - name: postgres
          image: {{ .Values.image.repository }}:{{ .Values.image.tag }}
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          ports:
            - name: tcp-postgres
              containerPort: 5432
              protocol: TCP
          env:
            - name: POSTGRES_DB
              value: {{ $db.name | quote }}
            - name: POSTGRES_USER
              valueFrom:
                secretKeyRef:
                  name: {{ $db.host }}-credentials
                  key: username
            - name: POSTGRES_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: {{ $db.host }}-credentials
                  key: password
          # pg_isready is cheap, but it is still an exec probe: give it an explicit timeout.
          readinessProbe:
            exec:
              command: ["pg_isready", "-U", {{ $db.user | quote }}, "-d", {{ $db.name | quote }}]
            periodSeconds: 5
            timeoutSeconds: 5
          livenessProbe:
            tcpSocket:
              port: tcp-postgres
            periodSeconds: 20
            timeoutSeconds: 3
          volumeMounts:
            - name: data
              mountPath: /var/lib/postgresql
          resources:
            {{- toYaml .Values.resources | nindent 12 }}
      volumes:
        - name: data
          {{- if .Values.persistence.enabled }}
          persistentVolumeClaim:
            claimName: {{ .Values.name }}-data
          {{- else }}
          emptyDir: {}
          {{- end }}
{{- if .Values.persistence.enabled }}
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: {{ .Values.name }}-data
  labels:
    {{- include "sysops.labels" . | nindent 4 }}
spec:
  accessModes: ["ReadWriteOnce"]
  {{- with .Values.persistence.storageClass }}
  storageClassName: {{ . }}
  {{- end }}
  resources:
    requests:
      storage: {{ .Values.persistence.size }}
{{- end }}
{{- end }}

{{/* An SPA behind its own nginx reverse proxy. */}}
{{- define "sysops.spa.all" -}}
apiVersion: v1
kind: Service
metadata:
  name: {{ .Values.name }}
  labels:
    {{- include "sysops.labels" . | nindent 4 }}
spec:
  type: ClusterIP
  selector:
    {{- include "sysops.selectorLabels" . | nindent 4 }}
  ports:
    - name: http
      port: 8080
      targetPort: http
      protocol: TCP
      appProtocol: http
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Values.name }}
  labels:
    {{- include "sysops.labels" . | nindent 4 }}
spec:
  replicas: {{ .Values.replicaCount }}
  selector:
    matchLabels:
      {{- include "sysops.selectorLabels" . | nindent 6 }}
  template:
    metadata:
      labels:
        {{- include "sysops.podLabels" . | nindent 8 }}
      annotations:
        {{- include "sysops.podAnnotations" . | nindent 8 }}
    spec:
      containers:
        - name: nginx
          image: {{ include "sysops.image" . | quote }}
          imagePullPolicy: {{ .Values.global.image.pullPolicy }}
          ports:
            - name: http
              containerPort: 8080
              protocol: TCP
          env:
            # Deployment-wide theme default (Helm: global.ui.theme), exposed to the page as
            # /config.js by the nginx entrypoint.
            - name: UI_THEME
              value: {{ .Values.global.ui.theme | quote }}
            - name: API_BASE
              value: {{ .Values.apiBase | default "/svc" | quote }}
          readinessProbe:
            httpGet:
              path: /actuator/health
              port: http
            periodSeconds: 10
          livenessProbe:
            httpGet:
              path: /actuator/health
              port: http
            periodSeconds: 20
          resources:
            {{- toYaml .Values.resources | nindent 12 }}
{{- end }}
