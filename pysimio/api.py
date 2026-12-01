import requests
import json
from http_exceptions import HTTPException, UnauthorizedException
from tenacity import retry, retry_if_exception_type, stop_after_attempt
from pydantic import TypeAdapter
from pysimio.exceptions import AuthenticationError, IncompatibleVersionError
from pysimio.logger import logger
from pysimio.classes import (
    ConstraintRecord,
    ExperimentRuns,
    ExperimentRunProgress,
    ExperimentRunScenarioImportExportStatus,
    ExperimentRunScenarioResponseDataComputedResults,
    InventoryReviewRecord,
    LogSchemaDetails,
    MaterialUsageRecord,
    PeriodicOutputStatisticRecord,
    PeriodicStateStatisticRecord,
    PeriodicTallyStatisticRecord,
    Project,
    ResourceCapacityRecord,
    ResourceInfoRecord,
    ResourceStateRecord,
    ResourceUsageRecord,
    RunsInProgressStatistics,
    SimioExperiment,
    SimioModel,
    SimioTableSchema,
    StateObservationRecord,
    TableRowData,
    TallyObservationRecord,
    TaskRecord,
    TaskStateRecord,
    TimeOptions,
    TransporterUsageRecord,
)

def _validatePaging(page, pageSize):
    # Portal returns 400 when page is sent without page_size. Fail here, outside the
    # methods' catch-all handlers, so the caller gets an error instead of None.
    if page is not None and pageSize is None:
        raise ValueError("pageSize is required when page is specified")


class pySimio():
    def __init__(self, 
                 baseURL: str
                ):
        self.apiURL = f"{baseURL}/api"
        self.authToken = None
        self.headers = {
            "accept": "application/json",
            "Authorization": ""
            }
        self.personalAccessToken = None
        self.logger = logger
        self.samlResponse = None
        self.portalVersion = ""

    def status(self):
        """
        Return the current heartbeat status from the Simio Portal Instance

        Returns:
            bool: The status of the Server. (True is Up, False is Down)
        """        
        apiStatus = requests.get(f"{self.apiURL}/v1/heartbeat", headers=self.headers)
        if apiStatus.status_code == 204:
            return True
        else:
            return False
    
    def reauthenticate(self):
        """Attempts to reauthenticate to the API using the PAT provided during authentication

        Raises:
            AuthenticationError: Indicates that reauthentication failed

        Returns:
            bool: Returns True if reauthentication request was successful
        """        
        try:
            if self.personalAccessToken is not None:
                self.authenticate(personalAccessToken=self.personalAccessToken)
                return True
            elif self.samlResponse is not None:
                self.authenticate(samlResponse=self.samlResponse)
            else:
                raise AuthenticationError
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
    
    def authenticate(self, 
                     personalAccessToken: str = None,
                     samlResponse: str = None
                    ):
        try:
            if samlResponse is not None:
                self.samlResponse = samlResponse
                authBody = {
                    "samlResponse": samlResponse
                }
            else:
                self.personalAccessToken = personalAccessToken
                authBody = {
                    "personalAccessToken": personalAccessToken
                }
            authenticationRequest = requests.post(f"{self.apiURL}/auth", json=authBody)
            if authenticationRequest.status_code == 200:
                authenticationRequest = authenticationRequest.json()
                if authenticationRequest["token"]:
                    self.authToken = authenticationRequest["token"]
                    self.headers['Authorization'] = f"Bearer {self.authToken}"
                    self.portalVersion = authenticationRequest.get("version", "")
                else:
                    raise AuthenticationError
            else:
                raise HTTPException.from_status_code(status_code=authenticationRequest.status_code)(message=authenticationRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    def is_version_compatible(self, compatible_version: str):
        def parse_version(v):
            try:
                if not v:
                    return (0, 0)
                parts = v.split('.')[:2]
                return tuple(int(part) if part.isdigit() else 0 for part in parts + ['0', '0'][:2 - len(parts)])
            except Exception:
                return (0, 0)

        compatible_major, compatible_minor = parse_version(compatible_version)
        current_major, current_minor = parse_version(self.portalVersion)

        return (current_major, current_minor) >= (compatible_major, compatible_minor)
            
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getModels(self, 
                  project_id: int = None, 
                  owned_models: bool = False, 
                  include_published: bool = False
                ):
        """Returns a json list of all current models

        Args:
            project_id (int, optional): _description_. Defaults to None.
            owned_models (bool, optional): _description_. Defaults to False.
            include_published (bool, optional): _description_. Defaults to False.

        Raises:
            HTTPException.from_status_code: _description_

        Returns:
            _type_: _description_
        """        
        try:
            params = []
            if project_id is not None:
                params.append(('project_id', project_id))
            if owned_models:
                params.append(('owned_models', owned_models))
            if include_published:
                params.append(('include_published', include_published))
            modelsRequest = requests.get(f"{self.apiURL}/v1/models", params=params, headers=self.headers)
            if modelsRequest.status_code == 200:
                data = modelsRequest.json()
                return [SimioModel.model_validate(item) for item in data]
            elif modelsRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=modelsRequest.status_code)(message=modelsRequest.text)
        except Exception:
            pass

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getModel(self, 
                 model_id: int
                ):
        try:
            modelRequest = requests.get(f"{self.apiURL}/v1/models/{model_id}", headers=self.headers)
            if modelRequest.status_code == 200:
                return SimioModel.model_validate(modelRequest.json())
            else:
                raise HTTPException.from_status_code(status_code=modelRequest.status_code)(message=modelRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getModelTable(self, 
                      model_id: int, 
                      table_name: str = None
                    ):
        try:
            params = []
            if table_name is not None:
                params.append(("table_name", table_name))
            modelTableRequest = requests.get(f"{self.apiURL}/v1/models/{model_id}/table-schemas", headers=self.headers, params=params)
            if modelTableRequest.status_code == 200:
                data = modelTableRequest.json()
                return [SimioTableSchema.model_validate(item) for item in data]
            else:
                raise HTTPException.from_status_code(status_code=modelTableRequest.status_code)(message=modelTableRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getExperiments(self, 
                       model_id: int = None, 
                       include_published: bool = False
                    ):
        try:
            params = []
            if model_id is not None:
                params.append(('model_id', model_id))
            if include_published:
                params.append(('include_published', include_published))
            experimentsRequest = requests.get(f"{self.apiURL}/v1/experiments", params=params, headers=self.headers)
            if experimentsRequest.status_code == 200:
                data = experimentsRequest.json()
                return [SimioExperiment.model_validate(item) for item in data]
            elif experimentsRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=experimentsRequest.status_code)(message=experimentsRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
    
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getExperiment(self, 
                      experiment_id: int
                    ):
        try:
            experimentRequest = requests.get(f"{self.apiURL}/v1/experiments/{experiment_id}", headers=self.headers)
            if experimentRequest.status_code == 200:
                return SimioExperiment.model_validate(experimentRequest.json())
            else:
                raise HTTPException.from_status_code(status_code=experimentRequest.status_code)(message=experimentRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def publishPlan(self, 
                    publishName: str, 
                    publishDescription: str, 
                    experimentRunId: int, 
                    scenarioName: str
                ):
        try:
            requestBody = {
                "publishName": publishName,
                "publishDescription": publishDescription,
                "experimentRunId": experimentRunId,
                "scenarioName": scenarioName
            }
            publishRequest = requests.post(f"{self.apiURL}/v1/published-plans/publish-plan", headers=self.headers, json=requestBody)
            if publishRequest.status_code == 201:
                return True
            else:
                raise HTTPException.from_status_code(status_code=publishRequest.status_code)(message=publishRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def uploadAndPublishPlan(self, 
                             publishName: str, 
                             publishDescription: str, 
                             modelToPublish: str, 
                             modelFile: str
                            ):
        try:
            body = {
                "PublishName": publishName,
                "PublishDescription": publishDescription,
                "ModelToPublish": modelToPublish
            }
            request = requests.post(f"{self.apiURL}/v1/published-plans/upload-and-publish-plan", headers=self.headers, json=body, files={'file': open(modelFile, 'rb')})
            if request.status_code == 201:
                return request.text
            else:
               raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getRuns(self, 
                experimentId: int = None,
                experimentName: str = None,
                modelId: int = None
            ):
        try:
            params = []
            if experimentId is not None:
                params.append(('experiment_id', experimentId))
            if experimentName is not None:
                params.append(('name', experimentName))
            if modelId is not None:
                params.append(('model_id', modelId))
            request = requests.get(f"{self.apiURL}/v1/runs", headers=self.headers, params=params)
            if request.status_code == 200:
                data = request.json()
                return [ExperimentRuns.model_validate(item) for item in data]
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getRun(self, 
                runId: int = None
            ):
        try:
            request = requests.get(f"{self.apiURL}/v1/runs/{runId}", headers=self.headers)
            if request.status_code == 200:
                return ExperimentRuns.model_validate(request.json())
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
    
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getRunProgress(self, 
                runId: int = None
            ):
        try:
            request = requests.get(f"{self.apiURL}/v1/runs/{runId}/progress", headers=self.headers)
            if request.status_code == 200:
                return ExperimentRunProgress.model_validate(request.json())
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def deleteRun(self, 
                  runId: int
                ):
        try:
            request = requests.delete(f"{self.apiURL}/v1/runs/{runId}", headers=self.headers)
            if request.status_code == 204:
                return True
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def cancelRun(self, 
                  runId: int
                ):
        try:
            body = {
                "status": "cancelled"
            }
            request = requests.patch(f"{self.apiURL}/v1/runs/{runId}", headers=self.headers, json=body)
            if request.status_code == 204:
                return True
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
    
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def setRunTimeOptions(self, 
                          timeOptions: TimeOptions
                        ):
        try:
            runId = timeOptions.runId
            body = timeOptions.as_json()
            request = requests.put(f"{self.apiURL}/v1/runs/{runId}/time-options", headers=self.headers, json=body)
            if request.status_code == 204:
                return True
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
    
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def cancelPlan(self, 
                   runId: int, 
                   additionalRunId: int
                ):
        try:
            body = {
                "status": "cancelled"
            }
            request = requests.patch(f"{self.apiURL}/v1/runs/{runId}/additional-runs/{additionalRunId}", headers=self.headers, json=body)
            if request.status_code == 204:
                return True
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
    
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def createRun(self, 
                  modelId: int, 
                  experimentRunName: str
                ):
        try:
            body = {
                "modelId": modelId,
                "experimentRunName": experimentRunName
            }
            request = requests.post(f"{self.apiURL}/v1/runs/create", headers=self.headers, json=body)
            if request.status_code == 201:
                return TypeAdapter(int).validate_python(request.json())
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def startRun(self, 
                 experimentRunData: dict
                ):
        try:
            body = experimentRunData
            request = requests.post(f"{self.apiURL}/v1/runs/start-experiment-run", headers=self.headers, json=body)
            if request.status_code == 201:
                return TypeAdapter(int).validate_python(request.json())
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
    
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def createRunFromExisting(self, 
                              modelId: int, 
                              experimentRunName: str, 
                              sourceExperimentRunId: int, 
                              sourceExperimentRunScenarioName: str
                            ):
        try:
            body = {
                "modelId": modelId,
                "experimentRunName": experimentRunName,
                "sourceExperimentRunId": sourceExperimentRunId,
                "sourceExperimentRunScenarioName": sourceExperimentRunScenarioName
            }
            request = requests.post(f"{self.apiURL}/v1/runs/create-from-existing", headers=self.headers, json=body)
            if request.status_code == 201:
                return TypeAdapter(int).validate_python(request.json())
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
    
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def startRunFromExisting(self, 
                             existingExperimentRunId: int, 
                             runPlan: bool = True, 
                             runReplications: bool = True
                            ):
        try:
            body = {
                "existingExperimentRunId": existingExperimentRunId,
                "runPlan": runPlan,
                "runReplications": runReplications
            }
            request = requests.post(f"{self.apiURL}/v1/runs/start-existing-plan-run", headers=self.headers, json=body)
            if request.status_code == 201:
                return TypeAdapter(int).validate_python(request.json())
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
            
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getExport(self, 
                  runId: int, 
                  exportId: int
                  ):
        try:
            params = []
            if runId is not None:
                params.append(('run_id', runId))
            if exportId is not None:
                params.append(('export_id', exportId))
            request = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/exports/{exportId}", headers=self.headers, params=params)
            if request.status_code == 200:
                return ExperimentRunScenarioImportExportStatus.model_validate(request.json())
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
            
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getImport(self, 
                  runId: int, 
                  importId: int
                  ):
        try:
            params = []
            if runId is not None:
                params.append(('run_id', runId))
            if importId is not None:
                params.append(('export_id', importId))
            request = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/imports/{importId}", headers=self.headers, params=params)
            if request.status_code == 200:
                return ExperimentRunScenarioImportExportStatus.model_validate(request.json())
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
            
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getTableData(self, 
                  runId: int, 
                  scenarioName: str,
                  tableName: str,
                  page: int = None,
                  pageSize: int = None,
                  filter: str = None,
                  columns: list = None
                  ):
        _validatePaging(page, pageSize)
        try:
            params = []
            if runId is not None:
                params.append(('run_id', runId))
            if scenarioName is not None:
                params.append(('scenario_name', scenarioName))
            if tableName is not None:
                params.append(('table_name', tableName))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))

            if filter is not None:
                apiFilterCompatibleVersion = "19.283"
                if self.is_version_compatible(apiFilterCompatibleVersion):
                    params.append(('filter', filter))
                else:
                    raise IncompatibleVersionError(f"Filtering is not supported on portal versions below {apiFilterCompatibleVersion}. Current version is {self.portalVersion}.")
            if columns is not None:
                apiColumnsCompatibleVersion = "19.287"
                if self.is_version_compatible(apiColumnsCompatibleVersion):
                    params.append(('columns', columns))
                else:
                    raise IncompatibleVersionError(f"Column selection is not supported on portal versions below {apiColumnsCompatibleVersion}. Current version is {self.portalVersion}.")

            request = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/{scenarioName}/table-data/{tableName}", headers=self.headers, params=params)
            if request.status_code == 200:
                data = request.json()
                return [TableRowData.model_validate(item) for item in data]
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
            
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def deleteModel(self, 
                  modelId: int
                ):
        try:
            request = requests.delete(f"{self.apiURL}/v1/models/{modelId}", headers=self.headers)
            if request.status_code == 204:
                return True
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
            
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def deleteProject(self, 
                  projectId: int
                ):
        try:
            request = requests.delete(f"{self.apiURL}/v1/projects/{projectId}", headers=self.headers)
            if request.status_code == 204:
                return True
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
            
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def uploadProject(self, 
                             projectName: str, 
                             projectFile: str
                            ):
        try:
            body = json.dumps({"ProjectName": projectName}).encode('utf-8')
            files=[
                ('', ('', body, 'application/json')),
                ('',('projectFile',open(f'{projectFile}','rb'),'application/octet-stream'))
            ]
            request = requests.post(f"{self.apiURL}/v1/projects/upload", headers=self.headers, files=files)
            print(request.request.headers)
            print(request.request.body)
            if request.status_code == 201:
                return request.text
            else:
               raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getProjects(self):
        try:
            request = requests.get(f"{self.apiURL}/v1/projects", headers=self.headers)
            if request.status_code == 200:
                data = request.json()
                return [Project.model_validate(item) for item in data]
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getProject(self, 
                    projectId: int
                ):
        try:
            request = requests.get(f"{self.apiURL}/v1/projects/{projectId}", headers=self.headers)
            if request.status_code == 200:
                return Project.model_validate(request.json())
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")
    
    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def setControlValues(self, 
                          runId: int, 
                          scenarioName: str, 
                          controlName: str, 
                          controlValue: str
                        ):
        try:
            body = {
                "value": controlValue
            }
            request = requests.put(f"{self.apiURL}/v1/runs/{runId}/scenarios/{scenarioName}/control-values/{controlName}", headers=self.headers, json=body)
            if request.status_code == 204:
                return True
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenarios(self, 
                  run_id: int = None, 
                  include_observations: bool = False
                ): 
        try:
            params = []
            if run_id is not None:
                params.append(('run_id', run_id))
            if include_observations:
                params.append(('include_observations', include_observations))
            scenariosRequest = requests.get(f"{self.apiURL}/v1/runs/{run_id}/scenarios", params=params, headers=self.headers)
            if scenariosRequest.status_code == 200:
                data = scenariosRequest.json()
                return [ExperimentRunScenarioResponseDataComputedResults.model_validate(item) for item in data]
            elif scenariosRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosRequest.status_code)(message=scenariosRequest.text)
        except Exception:
            pass


    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def setScenarioName(self, 
                          runId: int, 
                          existingScenarioName: str, 
                          newScenarioName: str 
                        ):
        try:
            body = {
                "value": newScenarioName
            }
            request = requests.put(f"{self.apiURL}/v1/runs/{runId}/scenarios/{existingScenarioName}/name", headers=self.headers, json=body)
            if request.status_code == 204:
                return True
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def modifyDataConnectorConfiguration(self, 
                  runId: int,
                  scenarioName: str
                ):
        try:
            body = {
                "status": "cancelled"
            }
            request = requests.patch(f"{self.apiURL}/v1/runs/{runId}", headers=self.headers, json=body)
            if request.status_code == 204:
                return True
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosLogSchemas(self, 
                  runId: int,
                  logName: str = None
                ): 
        try:
            params = []
            params.append(('run_id', runId))
            if logName is not None:
                params.append(('log_name', logName))
            scenariosLogSchemaRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-schemas", params=params, headers=self.headers)
            if scenariosLogSchemaRequest.status_code == 200:
                data = scenariosLogSchemaRequest.json()
                return [LogSchemaDetails.model_validate(item) for item in data]
            elif scenariosLogSchemaRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogSchemaRequest.status_code)(message=scenariosLogSchemaRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosResourceUsageLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/resource-usage-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [ResourceUsageRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosResourceStateLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/resource-state-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [ResourceStateRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosResourceCapacityLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/resource-capacity-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [ResourceCapacityRecord.model_validate(item) for item in data]   
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosTransporterUsageLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/transporter-usage-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [TransporterUsageRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosConstraintLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/constraint-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [ConstraintRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosMaterialUsageLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/material-usage-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [MaterialUsageRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosInventoryReviewLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/inventory-review-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [InventoryReviewRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosStateObservationLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/state-observation-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200: 
                data = scenariosLogDataRequest.json()
                return [StateObservationRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosTallyObservationLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/tally-observation-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [TallyObservationRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosTaskLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/task-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [TaskRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosTaskStateLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/task-state-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [TaskStateRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosResourceInformationLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/resource-information-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [ResourceInfoRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosPeriodicOutputStatisticLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/periodic-output-statistic-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [PeriodicOutputStatisticRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosPeriodicStateStatisticLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/periodic-state-statistic-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [PeriodicStateStatisticRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    @retry(retry=retry_if_exception_type(UnauthorizedException), stop=stop_after_attempt(2), before=lambda retry_state: retry_state.args[0].reauthenticate())
    def getScenariosPeriodicTallyStatisticLogData(self, 
                  runId: int,
                  page: int = None,
                  pageSize: int = None
                ): 
        _validatePaging(page, pageSize)
        try:
            params = []
            params.append(('run_id', runId))
            if page is not None:
                params.append(('page', page))
            if pageSize is not None:
                params.append(('page_size', pageSize))
            scenariosLogDataRequest = requests.get(f"{self.apiURL}/v1/runs/{runId}/scenarios/log-data/periodic-tally-statistic-log", params=params, headers=self.headers)
            if scenariosLogDataRequest.status_code == 200:
                data = scenariosLogDataRequest.json()
                return [PeriodicTallyStatisticRecord.model_validate(item) for item in data]
            elif scenariosLogDataRequest.status_code == 204:
                return []
            else:
                raise HTTPException.from_status_code(status_code=scenariosLogDataRequest.status_code)(message=scenariosLogDataRequest.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")

    def getTotalRunsInProgress(self):
        try:
            request = requests.get(f"{self.apiURL}/v1/runs/total-runs-in-progress", headers=self.headers)
            if request.status_code == 200:
                data = request.json()
                return [RunsInProgressStatistics.model_validate(item) for item in data]
            else:
                raise HTTPException.from_status_code(status_code=request.status_code)(message=request.text)
        except Exception:
            self.logger.exception("An unhandled exception occurred - please try again")